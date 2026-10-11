// Restoring a pending-deletion account, below the screen — section 47.1; ADR
// 0011 (K2, S9-D3, S9-D10); REQ-CACHE-010.
//
// The repository's request and error mapping over the app's real client, the
// use case's fallback for an account already restored, and the controller
// resetting every user-scoped provider before the new session is held.

import 'package:constitutionx/core/errors/app_error.dart';
import 'package:constitutionx/core/network/api_client.dart';
import 'package:constitutionx/core/network/auth_interceptor.dart';
import 'package:constitutionx/core/security/token_store.dart';
import 'package:constitutionx/features/auth/application/auth_controller.dart';
import 'package:constitutionx/features/auth/application/auth_state.dart';
import 'package:constitutionx/features/auth/data/auth_remote_data_source.dart';
import 'package:constitutionx/features/auth/data/auth_repository_impl.dart';
import 'package:constitutionx/features/auth/domain/credentials.dart';
import 'package:constitutionx/features/learn/application/learn_controller.dart';
import 'package:constitutionx/features/learn/data/learn_remote_data_source.dart';
import 'package:constitutionx/shared/models/view_state.dart';
import 'package:flutter_test/flutter_test.dart';

import '../../../support/fake_api_adapter.dart';
import '../../../support/fake_auth_app.dart';
import '../../../support/learn_api.dart';

final _credentials = Credentials(
  email: ' pending@example.test ',
  password: ' exact pw ',
);

Future<AppError> _failure(Future<Object?> call) async {
  try {
    await call;
  } on AppError catch (error) {
    return error;
  }
  fail('expected an AppError');
}

void main() {
  test('cancellation is unauthenticated: never a bearer, never a refresh '
      '(S9-D3)', () {
    expect(unauthenticatedPaths, contains(cancelDeletionPath));
  });

  group('the repository', () {
    test('posts the trimmed email and exact password and returns the new '
        'session', () async {
      final app = await FakeAuthApp.start(signedIn: false);
      app.api.on(
        'POST',
        cancelDeletionPath,
        (_) => json(200, tokenPair('a-new', 'r-new')),
      );
      final repository = AuthRepositoryImpl(
        AuthRemoteDataSource(app.container().read(apiClientProvider)),
      );

      final tokens = await repository.cancelDeletion(_credentials);

      expect(app.api.requests.single.data, {
        'email': 'pending@example.test',
        'password': ' exact pw ',
      });
      expect(app.api.requests.single.headers['Authorization'], isNull);
      expect((tokens.accessToken, tokens.refreshToken), ('a-new', 'r-new'));
    });

    test('a 401 from cancellation is the wrong-credentials answer and is never '
        'refreshed, even with a session held', () async {
      final app = await FakeAuthApp.start(); // a session exists on the device
      app.api.on(
        'POST',
        cancelDeletionPath,
        (_) => json(401, envelope('AUTH_INVALID_CREDENTIALS')),
      );
      final repository = AuthRepositoryImpl(
        AuthRemoteDataSource(app.container().read(apiClientProvider)),
      );

      final error = await _failure(repository.cancelDeletion(_credentials));

      expect(error, const AppError(AppErrorCode.invalidCredentials));
      expect(app.api.count('POST', '/auth/refresh'), 0);
      expect(app.api.bearers('POST', cancelDeletionPath), [null]);
    });

    for (final (status, code, expected) in [
      (409, 'CONFLICT_INVALID_TRANSITION', AppErrorCode.invalidTransition),
      (
        403,
        'FORBIDDEN_ACCOUNT_DELETION_PENDING',
        AppErrorCode.accountDeletionPending,
      ),
      (403, 'FORBIDDEN_ACCOUNT_DISABLED', AppErrorCode.accountDisabled),
      (429, 'RATE_LIMITED', AppErrorCode.rateLimited),
    ]) {
      test('$status $code is ${expected.name}', () async {
        final app = await FakeAuthApp.start(signedIn: false);
        app.api.on(
          'POST',
          cancelDeletionPath,
          (_) => json(status, envelope(code)),
        );
        final repository = AuthRepositoryImpl(
          AuthRemoteDataSource(app.container().read(apiClientProvider)),
        );

        expect(
          await _failure(repository.cancelDeletion(_credentials)),
          AppError(expected),
        );
      });
    }

    test(
      'a 200 that is not a token pair is internal, and nothing is kept',
      () async {
        final app = await FakeAuthApp.start(signedIn: false);
        app.api.on(
          'POST',
          cancelDeletionPath,
          (_) => json(200, {
            'data': {'access_token': 'only'},
          }),
        );
        final container = app.container();
        final repository = AuthRepositoryImpl(
          AuthRemoteDataSource(container.read(apiClientProvider)),
        );

        expect(
          await _failure(repository.cancelDeletion(_credentials)),
          const AppError(AppErrorCode.internal),
        );
        expect(container.read(activeSessionProvider).tokens, isNull);
      },
    );
  });

  group('restoring through the auth controller', () {
    test('success holds only the fresh tokens and signs in', () async {
      final app = await FakeAuthApp.start(signedIn: false);
      app.api.on(
        'POST',
        cancelDeletionPath,
        (_) => json(200, tokenPair('a-new', 'r-new')),
      );
      final container = app.container();

      final update = await container
          .read(authControllerProvider.notifier)
          .restoreAccount(_credentials);

      expect(update, TokenUpdate.stored);
      expect(
        container.read(authControllerProvider),
        const AuthState.signedIn(),
      );
      expect(app.store.stored?.accessToken, 'a-new');
    });

    test(
      'an account already active is signed in to with the same credentials',
      () async {
        final app = await FakeAuthApp.start(signedIn: false);
        app.api
          ..on(
            'POST',
            cancelDeletionPath,
            (_) => json(409, envelope('CONFLICT_INVALID_TRANSITION')),
          )
          ..on('POST', loginPath, (_) => json(200, tokenPair('a-in', 'r-in')));
        final container = app.container();

        await container
            .read(authControllerProvider.notifier)
            .restoreAccount(_credentials);

        expect(
          [for (final r in app.api.requests) r.path],
          [cancelDeletionPath, loginPath],
        );
        expect(app.api.requests.last.data, app.api.requests.first.data);
        expect(app.store.stored?.accessToken, 'a-in');
      },
    );

    test('any other refusal is not swallowed, and nothing is held', () async {
      final app = await FakeAuthApp.start(signedIn: false);
      app.api.on(
        'POST',
        cancelDeletionPath,
        (_) => json(403, envelope('FORBIDDEN_ACCOUNT_DELETION_PENDING')),
      );
      final container = app.container();

      final error = await _failure(
        container
            .read(authControllerProvider.notifier)
            .restoreAccount(_credentials),
      );

      expect(error, const AppError(AppErrorCode.accountDeletionPending));
      expect(app.api.count('POST', loginPath), 0);
      expect(
        container.read(authControllerProvider),
        const AuthState.signedOut(),
      );
      expect(app.store.stored, isNull);
    });

    test(
      'every user-scoped provider is reset before the new session is held',
      () async {
        final app = await FakeAuthApp.start(); // a previous session's data
        scriptLearn(app.api);
        final container = app.container();
        final sub = container.listen(learnControllerProvider, (_, _) {});
        addTearDown(sub.close);
        await container.read(learnControllerProvider.notifier).load();
        expect(
          container.read(learnControllerProvider),
          isA<ViewSuccess<Object?>>(),
        );
        app.api.on(
          'POST',
          cancelDeletionPath,
          (_) => json(200, tokenPair('a-new', 'r-new')),
        );

        await container
            .read(authControllerProvider.notifier)
            .restoreAccount(_credentials);

        expect(
          container.read(learnControllerProvider),
          isA<ViewInitial<Object?>>(),
        );
        expect(app.api.count('GET', learnModulesPath), 1);
      },
    );
  });
}
