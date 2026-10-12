// Signing in as a different account — REQ-CACHE-007, REQ-CACHE-010; owner
// decision (checkpoint close): other accounts' local work is discarded only
// after informed confirmation, and before the new session is held.
//
// The whole app's providers over a scripted API and a real in-memory SQLite
// database. `user-a` left a queued progress event and an unresolved quiz
// attempt; `user-b` (who signs in) left one event of their own earlier. No
// real account is touched.

import 'dart:async';

import 'package:constitutionx/core/cache/app_database.dart';
import 'package:constitutionx/core/cache/local_user_data.dart';
import 'package:constitutionx/core/cache/owner_changed.dart';
import 'package:constitutionx/core/errors/app_error.dart';
import 'package:constitutionx/core/security/session_owner.dart';
import 'package:constitutionx/core/security/session_tokens.dart';
import 'package:constitutionx/core/security/token_store.dart';
import 'package:constitutionx/features/auth/application/account_switch.dart';
import 'package:constitutionx/features/auth/application/auth_controller.dart';
import 'package:constitutionx/features/auth/application/auth_state.dart';
import 'package:constitutionx/features/auth/domain/auth_repository.dart';
import 'package:constitutionx/features/auth/domain/credentials.dart';
import 'package:constitutionx/features/progress/data/progress_queue_store.dart';
import 'package:constitutionx/features/progress/domain/progress.dart';
import 'package:constitutionx/features/quiz/data/quiz_submission_store.dart';
import 'package:dio/dio.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';

import '../../../support/fake_api_adapter.dart';
import '../../../support/fake_auth_app.dart';
import '../../../support/fake_token_store.dart';

final _credentials = Credentials(email: 'b@example.test', password: 'pw');
final _now = DateTime.utc(2026, 10, 12, 9);

Future<void> _event(AppDatabase db, String owner, String id) =>
    ProgressQueueStore(db).enqueue(
      owner: owner,
      key: ContentKey(ProgressContent.article, id),
      type: ProgressEventType.completed,
      now: _now,
    );

/// `user-a`: an event and an unresolved attempt. `user-b`: one event, unless
/// [onlyUserA].
Future<AppDatabase> _device({bool onlyUserA = false}) async {
  final db = memoryDatabase();
  addTearDown(db.close);
  await _event(db, 'user-a', 'article-a');
  await QuizSubmissionStore(db).begin(
    owner: 'user-a',
    quizId: 'quiz-1',
    payload: '{"version":"v","answers":[]}',
    now: _now,
  );
  if (!onlyUserA) await _event(db, 'user-b', 'article-b');
  return db;
}

Future<int> _count(AppDatabase db, String owner) =>
    db.watchPendingCount(owner).first;

class _Switch {
  _Switch(this.app, this.db) : container = app.container();

  final FakeAuthApp app;
  final AppDatabase db;
  final ProviderContainer container;

  /// What each question asked, and whether a session was held at the time.
  final asked = <({int unsynced, bool sessionHeld})>[];

  /// A screen able to ask is present, and answers [discard].
  void answer({required bool discard}) {
    final prompt = container.read(accountSwitchPromptProvider.notifier)
      ..attach();
    container.listen<int?>(accountSwitchPromptProvider, (_, next) {
      if (next == null) return;
      asked.add((
        unsynced: next,
        sessionHeld: container.read(activeSessionProvider).tokens != null,
      ));
      scheduleMicrotask(() => prompt.answer(discard: discard));
    });
  }

  Future<void> signIn() =>
      container.read(authControllerProvider.notifier).signIn(_credentials);
}

Future<_Switch> _start({
  String signsInAs = 'user-b',
  FakeRoute? login,
  bool onlyUserA = false,
}) async {
  final db = await _device(onlyUserA: onlyUserA);
  final app = await FakeAuthApp.start(signedIn: false, database: db);
  app.api
    ..on(
      'POST',
      '/auth/login',
      login ?? (_) => json(200, tokenPair(jwtFor(signsInAs), 'refresh-new')),
    )
    ..on('POST', '/auth/logout', (_) => ResponseBody.fromString('', 204));
  return _Switch(app, db);
}

void main() {
  test('the same account signing back in is never asked and keeps its own '
      'work', () async {
    final s = await _start(signsInAs: 'user-a', onlyUserA: true)
      ..answer(discard: false);

    await s.signIn();

    expect(s.asked, isEmpty);
    expect(s.container.read(authControllerProvider), isA<SignedIn>());
    expect(await _count(s.db, 'user-a'), 2);
  });

  test('a different account is asked first, with both kinds of work counted, '
      'and no session is held while asking', () async {
    final s = await _start()
      ..answer(discard: true);

    await s.signIn();

    expect(s.asked, [(unsynced: 2, sessionHeld: false)]);
    expect(
      sessionOwnerOf(s.container.read(activeSessionProvider).tokens),
      'user-b',
    );
    expect(await _count(s.db, 'user-a'), 0, reason: 'discarded as confirmed');
    expect(await _count(s.db, 'user-b'), 1, reason: "the new user's own stay");
  });

  test(
    "a late write for the old account cannot recreate its purged rows",
    () async {
      final s = await _start()
        ..answer(discard: true);
      final currentOwner = s.container.read(sessionOwnerProvider);

      await s.signIn();

      // An event the old account's screen tried to record, landing after the
      // switch: its owner check runs inside the write's transaction.
      await expectLater(
        ProgressQueueStore(s.db).enqueue(
          owner: 'user-a',
          key: const ContentKey(ProgressContent.article, 'article-late'),
          type: ProgressEventType.completed,
          now: _now,
          isCurrent: () => currentOwner() == 'user-a',
        ),
        throwsA(isA<OwnerChanged>()),
      );
      await QuizSubmissionStore(s.db).finish('user-a', 'quiz-1');
      await QuizSubmissionStore(
        s.db,
      ).throttle('user-a', 'quiz-1', _now.add(const Duration(minutes: 1)));
      expect(await _count(s.db, 'user-a'), 0);
    },
  );

  test('cancelling erases nothing, holds and stores nothing, and ends the new '
      'session on the server with its own token', () async {
    final s = await _start()
      ..answer(discard: false);

    await expectLater(
      s.signIn(),
      throwsA(const AppError(AppErrorCode.accountSwitchCancelled)),
    );

    expect(s.container.read(activeSessionProvider).tokens, isNull);
    expect(s.app.store.stored, isNull);
    expect(s.container.read(authControllerProvider), isA<SignedOut>());
    expect(s.app.api.bearers('POST', '/auth/logout'), [
      'Bearer ${jwtFor('user-b')}',
    ]);
    expect(await _count(s.db, 'user-a'), 2);
    expect(await _count(s.db, 'user-b'), 1);
  });

  test('with no screen able to ask, the answer is "cancel", never '
      '"discard"', () async {
    final s = await _start(); // nobody attached

    await expectLater(
      s.signIn(),
      throwsA(const AppError(AppErrorCode.accountSwitchCancelled)),
    );
    expect(await _count(s.db, 'user-a'), 2);
    expect(s.app.store.stored, isNull);
  });

  test('the asking screen going away answers "cancel"', () async {
    final s = await _start();
    final prompt = s.container.read(accountSwitchPromptProvider.notifier)
      ..attach();
    s.container.listen<int?>(accountSwitchPromptProvider, (_, next) {
      if (next != null) scheduleMicrotask(prompt.detach);
    });

    await expectLater(
      s.signIn(),
      throwsA(const AppError(AppErrorCode.accountSwitchCancelled)),
    );
    expect(await _count(s.db, 'user-a'), 2);
  });

  test('a failed sign-in asks nothing and erases nothing', () async {
    final s =
        await _start(
            login: (_) => json(401, envelope('AUTH_INVALID_CREDENTIALS')),
          )
          ..answer(discard: true);

    await expectLater(
      s.signIn(),
      throwsA(const AppError(AppErrorCode.invalidCredentials)),
    );

    expect(s.asked, isEmpty);
    expect(await _count(s.db, 'user-a'), 2);
  });

  group('cleanup that cannot run', () {
    Future<(AdmitSession, _Repository, ActiveSession)> admit(
      LocalUserData data,
    ) async {
      final store = FakeTokenStore();
      final session = ActiveSession(store);
      await session.restore();
      final repository = _Repository();
      return (
        AdmitSession(
          repository: repository,
          session: session,
          localData: data,
          confirm: (_) async => true,
        ),
        repository,
        session,
      );
    }

    final tokens = sessionOf(jwtFor('user-b'), 'refresh-new');

    for (final (name, data) in [
      ('a purge that fails', _Broken(failPurge: true)),
      ('a count that fails', _Broken(failCount: true)),
    ]) {
      test(
        '$name holds nothing, ends the new tokens and says to try again',
        () async {
          final (gate, repository, session) = await admit(data);

          await expectLater(
            gate(tokens),
            throwsA(const AppError(AppErrorCode.localDataCleanupFailed)),
          );
          expect(session.tokens, isNull);
          expect(repository.discarded, [tokens]);
          expect(AppErrorCode.localDataCleanupFailed.isRetryable, isTrue);
        },
      );
    }
  });

  test('the warning names both kinds of work and the lost result recovery', () {
    final text = accountSwitchMessage(2);
    expect(text, contains('2 updates'));
    expect(text, contains('progress or quiz answers'));
    expect(text, contains('could then no longer be shown on this device'));
    expect(text, contains('stays with that account'));
  });
}

class _Broken implements LocalUserData {
  _Broken({this.failPurge = false, this.failCount = false});

  final bool failPurge;
  final bool failCount;

  @override
  Future<int> countOthers(String? owner) async =>
      failCount ? throw Exception('unreadable') : 2;

  @override
  Future<void> purgeOthers(String? owner) async {
    if (failPurge) throw Exception('unwritable');
  }

  @override
  Future<void> purge(String owner) async {}

  @override
  Stream<int> watchUnsynced(String owner) => Stream.value(0);
}

class _Repository implements AuthRepository {
  final discarded = <SessionTokens>[];

  @override
  Future<void> discard(SessionTokens tokens) async => discarded.add(tokens);

  @override
  Future<SessionTokens> signIn(Credentials c, {CancelToken? cancelToken}) =>
      throw UnimplementedError();

  @override
  Future<SessionTokens> cancelDeletion(
    Credentials c, {
    CancelToken? cancelToken,
  }) => throw UnimplementedError();

  @override
  Future<void> signOut(SessionTokens tokens) => throw UnimplementedError();
}
