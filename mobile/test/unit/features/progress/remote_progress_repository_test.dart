// The Progress API contract over the real client stack — section 24; spec
// v3.4 §9.5 (REQ-API-014), §9.6; ADR 0014.
//
// The real Dio client with its interceptors (request id, bearer, refresh once,
// the owner guard) over a scripted transport: what is sent, and how each
// answer is classified for the queue.

import 'dart:async';
import 'dart:convert';

import 'package:constitutionx/core/errors/app_error.dart';
import 'package:constitutionx/core/network/api_client.dart';
import 'package:constitutionx/core/security/session_owner.dart';
import 'package:constitutionx/core/security/session_signal.dart';
import 'package:constitutionx/core/security/token_store.dart';
import 'package:constitutionx/features/progress/data/remote_progress_repository.dart';
import 'package:constitutionx/features/progress/domain/progress.dart';
import 'package:constitutionx/features/progress/domain/progress_repository.dart';
import 'package:dio/dio.dart';
import 'package:flutter_test/flutter_test.dart';

import '../../../support/fake_api_adapter.dart';
import '../../../support/fake_auth_app.dart';
import '../../../support/fake_token_store.dart';

const _payload =
    '{"event_id":"e-1","event_type":"completed","module":"articles",'
    '"content_type":"article","content_id":"article-a",'
    '"occurred_at":"2026-10-12T09:30:00.000Z","properties":{}}';

Future<(RemoteProgressRepository, FakeApiAdapter, ActiveSession)> _repository({
  String owner = 'user-a',
}) async {
  final api = FakeApiAdapter();
  final session = ActiveSession(
    FakeTokenStore(stored: sessionOf(jwtFor(owner), 'refresh-1')),
  );
  await session.restore();
  final dio = buildApiClient(
    config: fakeConfig,
    session: session,
    signal: SessionSignal(),
    debugLogging: false,
    adapter: api,
  );
  return (RemoteProgressRepository(dio), api, session);
}

Map<String, Object?> _result({bool replayed = false}) => {
  'data': {
    'content_type': 'article',
    'content_id': 'article-a',
    'status': 'completed',
    'completed_at': '2026-10-12T09:30:00Z',
    'xp_awarded': 5,
    'xp_total': 25,
    'streak_days': 2,
  },
  'meta': {'replayed': replayed},
};

Future<SendOutcome> _send(
  RemoteProgressRepository repo, {
  String owner = 'user-a',
}) => repo.sendEvent(key: 'key-0000-0001', payload: _payload, owner: owner);

void main() {
  test(
    'an event is posted with its stored key and exactly its stored body',
    () async {
      final (repo, api, _) = await _repository();
      api.on('POST', progressEventsPath, (_) => json(200, _result()));

      final outcome = await _send(repo);

      final request = api.requests.single;
      expect(request.headers['Idempotency-Key'], 'key-0000-0001');
      expect(request.data, _payload, reason: 'sent as stored, never rebuilt');
      expect(request.headers['Authorization'], startsWith('Bearer '));
      final result = (outcome as SendConfirmed).result;
      expect(
        (result.item.status, result.xpAwarded, result.replayed),
        (ProgressStatus.completed, 5, false),
      );
    },
  );

  test('a replay is confirmed and marked as a replay', () async {
    final (repo, api, _) = await _repository();
    api.on(
      'POST',
      progressEventsPath,
      (_) => json(200, _result(replayed: true)),
    );

    final outcome = await _send(repo) as SendConfirmed;

    expect(outcome.result.replayed, isTrue);
  });

  test(
    'a request owned by another user is refused before it is sent',
    () async {
      final (repo, api, _) = await _repository(owner: 'user-b');
      api.on('POST', progressEventsPath, (_) => json(200, _result()));

      final outcome = await _send(repo); // owned by user-a

      expect(outcome, isA<SendSessionEnded>());
      expect(api.requests, isEmpty, reason: 'nothing left the device');
    },
  );

  test("a switch to another account during the 401 refresh never sends "
      "user A's event with user B's token", () async {
    final (repo, api, session) = await _repository();
    final refreshAnswer = Completer<ResponseBody>();
    api
      ..on(
        'POST',
        progressEventsPath,
        (_) => json(401, envelope('AUTH_SESSION_EXPIRED')),
      )
      ..on('POST', '/auth/refresh', (_) => refreshAnswer.future);
    final refreshing = api.arrival('POST', '/auth/refresh');

    final sending = _send(repo); // owned by user-a
    await refreshing;
    // User B signs in while user A's refresh is still in flight.
    await session.start(sessionOf(jwtFor('user-b'), 'refresh-b'));
    refreshAnswer.complete(
      json(200, tokenPair(jwtFor('user-a', n: 2), 'refresh-a2')),
    );

    expect(await sending, isA<SendSessionEnded>());
    expect(
      api.bearers('POST', progressEventsPath),
      ['Bearer ${jwtFor('user-a')}'],
      reason: "sent once, with A's own token; the retry was refused",
    );
    expect(
      sessionOwnerOf(session.tokens),
      'user-b',
      reason: "A's late refresh was discarded",
    );
  });

  test("a 401 that arrives after another account signed in is not retried "
      "with that account's newer token", () async {
    final (repo, api, session) = await _repository();
    final answer = Completer<ResponseBody>();
    api.on('POST', progressEventsPath, (_) => answer.future);
    final sent = api.arrival('POST', progressEventsPath);

    final sending = _send(repo); // owned by user-a
    await sent;
    await session.start(sessionOf(jwtFor('user-b'), 'refresh-b'));
    answer.complete(json(401, envelope('AUTH_SESSION_EXPIRED')));

    expect(await sending, isA<SendSessionEnded>());
    expect(api.bearers('POST', progressEventsPath), [
      'Bearer ${jwtFor('user-a')}',
    ]);
    expect(api.count('POST', '/auth/refresh'), 0);
  });

  test(
    'offline, timeouts and 5xx are transient; a 429 carries Retry-After',
    () async {
      final (repo, api, _) = await _repository();

      api.on('POST', progressEventsPath, offline);
      expect(
        (await _send(repo) as SendTransient).error,
        const AppError(AppErrorCode.offline),
      );

      api.on(
        'POST',
        progressEventsPath,
        (_) => json(503, envelope('UPSTREAM_UNAVAILABLE')),
      );
      expect(await _send(repo), isA<SendTransient>());

      api.on(
        'POST',
        progressEventsPath,
        (_) => ResponseBody.fromString(
          jsonEncode(envelope('RATE_LIMITED')),
          429,
          headers: {
            Headers.contentTypeHeader: [Headers.jsonContentType],
            'retry-after': ['17'],
          },
        ),
      );
      final limited = await _send(repo) as SendTransient;
      expect(limited.error, const AppError(AppErrorCode.rateLimited));
      expect(limited.retryAfter, const Duration(seconds: 17));
    },
  );

  test('validation, missing content and a key conflict are refused', () async {
    final (repo, api, _) = await _repository();
    for (final (status, code, expected) in [
      (400, 'VALIDATION_FAILED', AppErrorCode.validationFailed),
      (404, 'RESOURCE_NOT_FOUND', AppErrorCode.notFound),
      (
        409,
        'CONFLICT_IDEMPOTENCY_KEY_REUSED',
        AppErrorCode.idempotencyKeyReused,
      ),
    ]) {
      api.on('POST', progressEventsPath, (_) => json(status, envelope(code)));
      expect((await _send(repo) as SendRejected).error, AppError(expected));
    }
  });

  test(
    'an expired session is refreshed once; a refused refresh ends it',
    () async {
      final (repo, api, _) = await _repository();
      api
        ..on(
          'POST',
          progressEventsPath,
          (_) => json(401, envelope('AUTH_SESSION_EXPIRED')),
        )
        ..on(
          'POST',
          '/auth/refresh',
          (_) => json(401, envelope('AUTH_TOKEN_INVALID')),
        );

      expect(await _send(repo), isA<SendSessionEnded>());
      expect(api.count('POST', '/auth/refresh'), 1);
      expect(api.count('POST', progressEventsPath), 1);
    },
  );

  test(
    'a success that does not decode is transient: the same key returns it',
    () async {
      final (repo, api, _) = await _repository();
      api.on(
        'POST',
        progressEventsPath,
        (_) => json(200, {'data': 'nonsense'}),
      );

      expect(
        (await _send(repo) as SendTransient).error,
        const AppError(AppErrorCode.internal),
      );
    },
  );

  test('reads decode strictly: summary and progress pages', () async {
    final (repo, api, _) = await _repository();
    api
      ..on(
        'GET',
        summaryPath,
        (_) => json(200, {
          'data': {
            'xp_total': 25,
            'streak_days': 2,
            'last_activity_date': '2026-10-12',
          },
          'meta': <String, Object?>{},
        }),
      )
      ..on(
        'GET',
        progressPath,
        (_) => json(200, {
          'data': [
            {
              'content_type': 'learn_module',
              'content_id': 'module-1',
              'status': 'in_progress',
              'score': null,
              'completed_at': null,
              'updated_at': '2026-10-12T09:00:00Z',
            },
          ],
          'meta': {'page': 1, 'page_size': 100, 'total': 1, 'has_next': false},
        }),
      );

    final summary = await repo.fetchSummary();
    final page = await repo.fetchProgress();

    expect((summary.xpTotal, summary.streakDays), (25, 2));
    expect(summary.lastActivityDate, DateTime.utc(2026, 10, 12));
    expect(
      page.items.single.key,
      const ContentKey(ProgressContent.learnModule, 'module-1'),
    );
    expect(page.items.single.status, ProgressStatus.inProgress);
    expect(api.requests.last.queryParameters, {'page': 1, 'page_size': 100});

    api.on(
      'GET',
      summaryPath,
      (_) => json(200, {
        'data': {'xp_total': -1},
      }),
    );
    expect(repo.fetchSummary(), throwsA(const AppError(AppErrorCode.internal)));
  });
}
