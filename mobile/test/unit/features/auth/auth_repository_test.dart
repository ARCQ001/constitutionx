// The auth repository — section 36.3 (success, 4xx, 5xx, timeout, offline);
// REQ-FE-007, REQ-FE-010; ADR 0011 (K1, K2); Stage 9 decisions S9-D3, S9-D5.
//
// Every call goes through the app's own client over a scripted adapter, so
// the bearer rules and the error mapping under test are the real ones.

import 'dart:async';

import 'package:constitutionx/core/errors/app_error.dart';
import 'package:constitutionx/core/network/api_client.dart';
import 'package:constitutionx/core/network/auth_interceptor.dart';
import 'package:constitutionx/features/auth/application/auth_controller.dart';
import 'package:constitutionx/features/auth/data/auth_dtos.dart';
import 'package:constitutionx/features/auth/data/auth_remote_data_source.dart';
import 'package:constitutionx/features/auth/data/auth_repository_impl.dart';
import 'package:constitutionx/features/auth/domain/auth_repository.dart';
import 'package:constitutionx/features/auth/domain/credentials.dart';
import 'package:dio/dio.dart';
import 'package:flutter_test/flutter_test.dart';

import '../../../support/fake_api_adapter.dart';
import '../../../support/fake_auth_app.dart';
import '../../../support/fake_token_store.dart';

final _credentials = Credentials(
  email: '  a@example.test ',
  password: ' pass word ',
);

/// The repository over a signed-in app, with a fixed clock.
Future<(AuthRepository, FakeApiAdapter)> _repository() async {
  final app = await FakeAuthApp.start();
  final dio = app.container().read(apiClientProvider);
  return (
    AuthRepositoryImpl(AuthRemoteDataSource(dio), clock: () => fixtureTime),
    app.api,
  );
}

typedef _Case = (String, FakeRoute, AppErrorCode);

_Case _answer(int status, String code, AppErrorCode as) =>
    ('$status $code', (_) => json(status, envelope(code)), as);

Never _timeout(RequestOptions request) => throw DioException(
  requestOptions: request,
  type: DioExceptionType.receiveTimeout,
);

ResponseBody _noContent([RequestOptions? _]) =>
    ResponseBody.fromString('', 204);

void main() {
  test('sign-in sends the trimmed email and the exact password, with no '
      'bearer, and returns the session the server issued', () async {
    final (repository, api) = await _repository();
    api.on('POST', loginPath, (_) => json(200, tokenPair('a-2', 'r-2')));

    final tokens = await repository.signIn(_credentials);

    final request = api.requests.single;
    expect(request.data, {
      'email': 'a@example.test',
      'password': ' pass word ',
    });
    expect(request.headers['Authorization'], isNull); // S9-D3
    expect((tokens.accessToken, tokens.refreshToken), ('a-2', 'r-2'));
    expect(
      tokens.accessExpiresAt,
      fixtureTime.add(const Duration(seconds: 900)),
    );
  });

  for (final (name, route, code) in <_Case>[
    _answer(400, 'VALIDATION_FAILED', AppErrorCode.validationFailed),
    _answer(401, 'AUTH_INVALID_CREDENTIALS', AppErrorCode.invalidCredentials),
    _answer(403, 'FORBIDDEN_ACCOUNT_DISABLED', AppErrorCode.accountDisabled),
    _answer(
      403,
      'FORBIDDEN_ACCOUNT_DELETION_PENDING',
      AppErrorCode.accountDeletionPending,
    ),
    _answer(429, 'RATE_LIMITED', AppErrorCode.rateLimited),
    _answer(500, 'INTERNAL_ERROR', AppErrorCode.internal),
    _answer(503, 'UPSTREAM_UNAVAILABLE', AppErrorCode.upstreamUnavailable),
    ('a timeout', _timeout, AppErrorCode.upstreamUnavailable),
    ('offline', offline, AppErrorCode.offline),
    (
      'a 200 that is not a TokenPair',
      (_) => json(200, {
        'data': {'token_type': 'Bearer'},
      }),
      AppErrorCode.internal,
    ),
    (
      'a 200 without an envelope',
      (_) => json(200, ['x']),
      AppErrorCode.internal,
    ),
  ]) {
    test('sign-in: $name is ${code.name}, and never a refresh', () async {
      final (repository, api) = await _repository();
      api.on('POST', loginPath, route);

      await expectLater(
        repository.signIn(_credentials),
        throwsA(AppError(code)),
      );
      expect(api.count('POST', '/auth/refresh'), 0); // its own answer, S8-D5
    });
  }

  test('a sign-in cancelled before its answer is SignInCancelled, not an '
      'error to show (REQ-FE-010)', () async {
    final (repository, api) = await _repository();
    api.on('POST', loginPath, (_) => Completer<ResponseBody>().future);
    final cancelToken = CancelToken();
    final arrived = api.arrival('POST', loginPath);

    final result = repository.signIn(_credentials, cancelToken: cancelToken);
    await arrived;
    cancelToken.cancel();

    await expectLater(result, throwsA(isA<SignInCancelled>()));
  });

  test('sign-out sends the refresh token under the session bearer, and a 204 '
      'ends it', () async {
    final (repository, api) = await _repository();
    api.on('POST', logoutPath, _noContent);

    await repository.signOut(sessionOf('access-1', 'refresh-1'));

    final request = api.requests.single;
    expect(request.data, {'refresh_token': 'refresh-1'});
    expect(request.headers['Authorization'], 'Bearer access-1');
  });

  for (final (name, route, code) in <_Case>[
    _answer(503, 'UPSTREAM_UNAVAILABLE', AppErrorCode.upstreamUnavailable),
    ('a timeout', _timeout, AppErrorCode.upstreamUnavailable),
    ('offline', offline, AppErrorCode.offline),
  ]) {
    test('sign-out: $name is ${code.name}', () async {
      final (repository, api) = await _repository();
      api.on('POST', logoutPath, route);

      await expectLater(
        repository.signOut(sessionOf('access-1', 'refresh-1')),
        throwsA(AppError(code)),
      );
    });
  }

  test(
    'login is a path that never carries a bearer; logout is not (S9-D3)',
    () {
      expect(unauthenticatedPaths, contains(loginPath));
      expect(unauthenticatedPaths, isNot(contains(logoutPath)));
    },
  );

  test('the request bodies never print the password or the token', () {
    final texts = [
      '${LoginRequest.from(_credentials)}',
      '${const LogoutRequest(refreshToken: 'refresh-1')}',
    ];

    expect(texts.join(), isNot(contains('pass word')));
    expect(texts.join(), isNot(contains('refresh-1')));
    expect(texts.join(), isNot(contains('example')));
  });

  test('the app binds this repository', () async {
    final app = await FakeAuthApp.start();

    expect(
      app.container().read(authRepositoryProvider),
      isA<AuthRepositoryImpl>(),
    );
  });
}
