// Bearer authentication and single-flight refresh — REQ-FE-006, REQ-FE-007;
// ADR 0011 (Mobile, D17, K2); Stage 9 decisions S9-D3, S9-D4, S9-D6, S9-D10.
//
// Every race is decided by Completers the test controls, never by time:
// answers are held until released, tests wait for a request to arrive, and
// the cancellation cases await the interceptor's own decision directly.

import 'dart:async';

import 'package:constitutionx/core/config/app_config.dart';
import 'package:constitutionx/core/errors/app_error.dart';
import 'package:constitutionx/core/network/api_client.dart';
import 'package:constitutionx/core/network/api_error_mapper.dart';
import 'package:constitutionx/core/network/auth_interceptor.dart';
import 'package:constitutionx/core/network/token_refresher.dart';
import 'package:constitutionx/core/security/session_signal.dart';
import 'package:constitutionx/core/security/token_store.dart';
import 'package:dio/dio.dart';
import 'package:flutter_test/flutter_test.dart';

import '../../../support/fake_api_adapter.dart';
import '../../../support/fake_token_store.dart';

final _config = AppConfig.resolve(
  rawBaseUrl: 'https://api.example.test',
  rawEnvironment: 'development',
);

const _expired = AppError(AppErrorCode.authSessionExpired);

class _App {
  _App(this.api, this.store, this.session) {
    dio = buildApiClient(
      config: _config,
      session: session,
      signal: signal,
      debugLogging: false,
      adapter: api,
      clock: () => fixtureTime,
    );
    final subscription = signal.signOuts.listen((_) => signOuts++);
    addTearDown(subscription.cancel);
  }

  final FakeApiAdapter api;
  final FakeTokenStore store;
  final ActiveSession session;
  final signal = SessionSignal();
  late final Dio dio;
  int signOuts = 0;

  static Future<_App> signedIn({List<String>? log}) async {
    final stored = sessionOf('access-1', 'refresh-1');
    final store = FakeTokenStore(stored: stored, log: log);
    final session = ActiveSession(store);
    await session.restore();
    return _App(FakeApiAdapter(log), store, session);
  }

  void refreshAnswers(FakeRoute route) => api.on('POST', refreshPath, route);

  int get refreshes => api.count('POST', refreshPath);

  int calls(String path) => api.count('GET', path);

  TokenRefresher refresher() =>
      TokenRefresher(dio: dio, session: session, signal: signal);
}

/// 200 for the rotated token, the session-ending 401 for any other.
FakeRoute _protected(String body) =>
    (request) => request.headers['Authorization'] == 'Bearer access-2'
    ? json(200, {'data': body})
    : json(401, envelope('AUTH_SESSION_EXPIRED'));

ResponseBody _rotated([RequestOptions? _]) =>
    json(200, tokenPair('access-2', 'refresh-2'));

typedef _Case = (String, FakeRoute, AppErrorCode);

/// A refresh answered with an error envelope, and what the request then is.
_Case _down(int status, String code, AppErrorCode as) =>
    ('$status', (_) => json(status, envelope(code)), as);

Future<DioException> _failure(Future<Object?> request) async {
  try {
    await request;
  } on DioException catch (error) {
    return error;
  }
  throw StateError('the request succeeded');
}

/// Lets every pending microtask run, 50 turns; no timer is involved.
Future<void> _settle() =>
    Future.forEach(List.filled(50, 0), (_) => Future<void>.value());

class _Requests extends RequestInterceptorHandler {
  @override
  void next(RequestOptions requestOptions) {}
}

/// Records what the interceptor decided, instead of continuing the chain.
class _Errors extends ErrorInterceptorHandler {
  final passed = <DioException>[];

  @override
  void next(DioException error) => passed.add(error);
}

void main() {
  test('only protected requests carry the bearer, and only while signed '
      'in', () async {
    final app = await _App.signedIn();
    const paths = ['/me', '/auth/login', '/auth/register', refreshPath];
    for (final path in paths) {
      app.api.on('POST', path, (_) => json(200, {'data': null}));
      await app.dio.post<Object?>(path);
    }
    await app.session.clear();
    final error = envelope('AUTH_TOKEN_INVALID');
    app.api.on('GET', '/me', (_) => json(401, error));
    await _failure(app.dio.get<Object?>('/me'));

    expect(app.api.bearers('POST', '/me'), ['Bearer access-1']);
    for (final path in paths.skip(1)) {
      expect(app.api.bearers('POST', path), [null]);
    }
    expect(app.api.bearers('GET', '/me'), [null]);
    expect(app.refreshes, 1); // only the explicit POST above: no refresh
  });

  test('concurrent 401s share one refresh, and each request is retried once '
      'with the new token', () async {
    final app = await _App.signedIn();
    final answer = Completer<ResponseBody>();
    app.refreshAnswers((_) => answer.future);
    const paths = ['/a', '/b', '/c'];
    for (final path in paths) {
      app.api.on('GET', path, _protected(path));
    }
    final arrived = app.api.arrival('POST', refreshPath);
    final finished = <String>[];
    final requests = [
      for (final path in paths)
        app.dio.get<Object?>(path).whenComplete(() => finished.add(path)),
    ];

    final refresh = await arrived;
    await _settle();
    expect([for (final path in paths) app.calls(path)], [1, 1, 1]);
    expect(finished, isEmpty); // all three wait on the one refresh
    answer.complete(_rotated());
    final responses = await Future.wait(requests);

    final bodies = [for (final r in responses) r.data];
    expect(bodies, [
      for (final path in paths) {'data': path},
    ]);
    expect(app.refreshes, 1);
    expect(refresh.data, {'refresh_token': 'refresh-1'});
    for (final path in paths) {
      final bearers = app.api.bearers('GET', path);
      expect(bearers, ['Bearer access-1', 'Bearer access-2']);
    }
    expect(app.session.tokens?.accessToken, 'access-2');
    expect(app.store.stored?.refreshToken, 'refresh-2');
  });

  test('a 401 for an older token is retried with the newer one, without a '
      'second refresh', () async {
    final app = await _App.signedIn();
    final held = Completer<ResponseBody>();
    app.api.on('GET', '/slow', (request) {
      final old = request.headers['Authorization'] == 'Bearer access-1';
      return old ? held.future : json(200, {'data': 'slow'});
    });
    app.api.on('GET', '/fast', _protected('fast'));
    app.refreshAnswers(_rotated);
    final arrived = app.api.arrival('GET', '/slow');
    final slow = app.dio.get<Object?>('/slow');
    await arrived; // sent with access-1; its answer is held

    await app.dio.get<Object?>('/fast'); // 401, refresh, now access-2
    held.complete(json(401, envelope('AUTH_SESSION_EXPIRED')));

    expect((await slow).data, {'data': 'slow'});
    expect(app.refreshes, 1);
    final bearers = app.api.bearers('GET', '/slow');
    expect(bearers, ['Bearer access-1', 'Bearer access-2']);
  });

  test('the retry is the last attempt: its own 401 is final', () async {
    final app = await _App.signedIn();
    final error = envelope('AUTH_SESSION_EXPIRED');
    app.api.on('GET', '/me', (_) => json(401, error));
    app.refreshAnswers(_rotated);

    final failure = await _failure(app.dio.get<Object?>('/me'));

    expect(appErrorFor(failure), _expired);
    expect((app.calls('/me'), app.refreshes), (2, 1));
  });

  for (final (status, code, expected) in [
    (401, 'AUTH_INVALID_CREDENTIALS', AppErrorCode.invalidCredentials),
    (403, 'FORBIDDEN_NOT_PERMITTED', AppErrorCode.internal),
    (429, 'RATE_LIMITED', AppErrorCode.rateLimited),
  ]) {
    test('a $status $code is the request\'s own answer (S8-D5)', () async {
      final app = await _App.signedIn();
      app.api.on('DELETE', '/me', (_) => json(status, envelope(code)));
      final request = app.dio.delete<Object?>('/me', data: {'password': 'x'});

      final failure = await _failure(request);

      expect(appErrorFor(failure), AppError(expected));
      expect((app.api.count('DELETE', '/me'), app.refreshes), (1, 0));
    });
  }

  test('a 401 without a readable code is taken as the session ending '
      '(S9-D3)', () async {
    final app = await _App.signedIn();
    app.api.on('GET', '/me', (request) {
      final rotated = request.headers['Authorization'] == 'Bearer access-2';
      return rotated
          ? json(200, {'data': 'me'})
          : ResponseBody.fromString('<html>proxy</html>', 401);
    });
    app.refreshAnswers(_rotated);

    expect((await app.dio.get<Object?>('/me')).data, {'data': 'me'});
    expect(app.refreshes, 1);
  });

  for (final status in [401, 400]) {
    test('a refresh refused with $status ends the session: cleared, '
        'signalled, and every waiting request expired', () async {
      final app = await _App.signedIn();
      final error = envelope('AUTH_SESSION_EXPIRED');
      app.refreshAnswers((_) => json(status, error));
      for (final path in ['/a', '/b']) {
        app.api.on('GET', path, _protected(path));
      }

      final failures = await Future.wait([
        for (final path in ['/a', '/b']) _failure(app.dio.get<Object?>(path)),
      ]);

      expect({for (final f in failures) appErrorFor(f)}, {_expired});
      expect((app.session.tokens, app.store.stored), (null, null));
      expect((app.signOuts, app.refreshes, app.calls('/a')), (1, 1, 1));
    });
  }

  for (final (name, route, expected) in <_Case>[
    ('offline', offline, AppErrorCode.offline),
    _down(503, 'UPSTREAM_UNAVAILABLE', AppErrorCode.upstreamUnavailable),
    _down(429, 'RATE_LIMITED', AppErrorCode.rateLimited),
    _down(500, 'INTERNAL_ERROR', AppErrorCode.internal),
    ('malformed', (_) => json(200, {'data': 'nope'}), AppErrorCode.internal),
  ]) {
    test('an unavailable refresh ($name) keeps the credentials and fails the '
        'request with a retryable error (D17)', () async {
      final app = await _App.signedIn();
      app.refreshAnswers(route);
      app.api.on('GET', '/me', _protected('me'));

      final error = appErrorFor(await _failure(app.dio.get<Object?>('/me')));

      expect((error, error?.isRetryable), (AppError(expected), true));
      expect(app.session.tokens?.accessToken, 'access-1');
      expect(app.store.stored?.accessToken, 'access-1');
      expect((app.signOuts, app.calls('/me')), (0, 1));
    });
  }

  test('the rotated pair is stored before the request is retried, and a '
      'failed store still serves this run (S9-D6)', () async {
    final log = <String>[];
    final app = await _App.signedIn(log: log);
    app.api.on('GET', '/me', _protected('me'));
    app.refreshAnswers(_rotated);
    await app.dio.get<Object?>('/me');

    expect(log, [
      'store.read',
      'GET /me Bearer access-1',
      'POST $refreshPath no bearer',
      'store.write',
      'GET /me Bearer access-2',
    ]);

    final failing = await _App.signedIn();
    failing.store.failWrites = true;
    failing.api.on('GET', '/me', _protected('me'));
    failing.refreshAnswers(_rotated);
    expect((await failing.dio.get<Object?>('/me')).data, {'data': 'me'});
    expect(failing.session.tokens?.accessToken, 'access-2');
    expect(failing.store.stored?.accessToken, 'access-1');
  });

  test('a refresh that returns after sign-out is dropped (S9-D10)', () async {
    final app = await _App.signedIn();
    final answer = Completer<ResponseBody>();
    app.refreshAnswers((_) => answer.future);
    app.api.on('GET', '/me', _protected('me'));
    final arrived = app.api.arrival('POST', refreshPath);
    final result = _failure(app.dio.get<Object?>('/me'));

    await arrived;
    await app.session.clear(); // signed out while the refresh is out
    answer.complete(_rotated());

    expect(appErrorFor(await result), _expired);
    expect((app.session.tokens, app.store.stored), (null, null));
    expect((app.store.writes, app.signOuts, app.calls('/me')), (0, 0, 1));
  });

  group('a cancelled request is never refreshed or sent again', () {
    late _App app;
    late List<RequestOptions> retried;
    late AuthInterceptor interceptor;
    late RequestOptions request;
    late _Errors handler;

    setUp(() async {
      app = await _App.signedIn();
      retried = [];
      handler = _Errors();
      interceptor = AuthInterceptor(
        session: app.session,
        refresher: app.refresher(),
        retry: (options) async {
          retried.add(options);
          return Response(requestOptions: options, statusCode: 200);
        },
      );
      request = RequestOptions(path: '/me', cancelToken: CancelToken());
      interceptor.onRequest(request, _Requests()); // carries access-1
    });

    test('cancelled before its answer', () async {
      final cancelled = DioException.requestCancelled(
        requestOptions: request,
        reason: 'disposed',
      );

      await interceptor.onError(cancelled, handler);

      expect(handler.passed, [cancelled]);
      expect((retried.length, app.refreshes), (0, 0));
      expect(appErrorFor(cancelled), isNull);
    });

    test('cancelled while waiting for the refresh', () async {
      final answer = Completer<ResponseBody>();
      app.refreshAnswers((_) => answer.future);
      final expired = DioException.badResponse(
        statusCode: 401,
        requestOptions: request,
        response: Response(
          requestOptions: request,
          statusCode: 401,
          data: envelope('AUTH_SESSION_EXPIRED'),
        ),
      );
      final arrived = app.api.arrival('POST', refreshPath);
      final decided = interceptor.onError(expired, handler);

      await arrived;
      request.cancelToken!.cancel('disposed');
      answer.complete(_rotated());
      await decided;

      expect(handler.passed, [expired]);
      expect(retried, isEmpty);
      expect(app.session.tokens?.accessToken, 'access-2'); // still refreshed
    });
  });

  test('the refresher runs one call however many ask, and a new one after it '
      'finishes', () async {
    final app = await _App.signedIn();
    final refresher = app.refresher();
    app.refreshAnswers(_rotated);

    final first = refresher.refresh();
    expect(identical(refresher.refresh(), first), isTrue);
    expect((await first).toString(), 'Refreshed()'); // never the token
    app.refreshAnswers((_) => json(200, tokenPair('access-3', 'refresh-3')));
    expect(await refresher.refresh(), isA<Refreshed>());
    expect(app.refreshes, 2);

    await app.session.clear();
    expect(await refresher.refresh(), isA<RefreshRejected>()); // nothing left
    expect(app.refreshes, 2);
  });
}
