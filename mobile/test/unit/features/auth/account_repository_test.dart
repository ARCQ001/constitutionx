// The account repository over the API — ADR 0011 (K1, K2, K3, D6, D7, S8-D5,
// S9-D3); section 36.3.
//
// Through the app's own client over a scripted adapter, so the bearer, the
// refresh rules and the error mapping under test are the real ones.
// Registration carries no bearer and never refreshes; `/auth/me` carries the
// bearer; a wrong password on deletion is the request's own answer and never
// ends the session. Every body is synthetic, and no real account is touched.

import 'package:constitutionx/core/errors/app_error.dart';
import 'package:constitutionx/core/network/api_client.dart';
import 'package:constitutionx/core/security/token_store.dart';
import 'package:constitutionx/features/auth/data/account_remote_data_source.dart';
import 'package:constitutionx/features/auth/data/account_repository_impl.dart';
import 'package:constitutionx/features/auth/domain/account.dart';
import 'package:constitutionx/features/auth/domain/account_repository.dart';
import 'package:flutter_test/flutter_test.dart';

import '../../../support/fake_api_adapter.dart';
import '../../../support/fake_auth_app.dart';

Map<String, Object?> _profileBody({String? displayName = 'Fixture Reader'}) => {
  'data': {
    'id': 'fixture-user',
    'email': 'reader@example.test',
    'display_name': displayName,
    'timezone_offset_minutes': 330,
    'created_at': '2026-10-01T12:00:00Z',
  },
  'meta': <String, Object?>{},
};

const Map<String, Object?> _receipt = {
  'data': {
    'status': 'deletion_requested',
    'deletion_requested_at': '2026-10-11T10:00:00Z',
    'purge_after': '2026-11-10T10:00:00Z',
  },
  'meta': <String, Object?>{},
};

Future<(AccountRepository, FakeAuthApp)> _repository({
  bool signedIn = true,
}) async {
  final app = await FakeAuthApp.start(signedIn: signedIn);
  final container = app.container();
  final dio = container.read(apiClientProvider);
  return (AccountRepositoryImpl(AccountRemoteDataSource(dio)), app);
}

Future<AppError> _failure(Future<Object?> call) async {
  try {
    await call;
  } on AppError catch (error) {
    return error;
  }
  fail('expected an AppError');
}

final _registration = Registration(
  email: ' reader@example.test ',
  password: 'fixture-pass-12',
  confirmation: 'fixture-pass-12',
);

void main() {
  group('registration', () {
    test('posts the trimmed email and exact password with no bearer, and '
        'returns the new profile', () async {
      final (repository, app) = await _repository(signedIn: false);
      app.api.on('POST', registerPath, (_) => json(201, _profileBody()));

      final profile = await repository.register(_registration);

      final request = app.api.requests.single;
      expect(request.data, {
        'email': 'reader@example.test',
        'password': 'fixture-pass-12',
      });
      expect(request.headers['Authorization'], isNull);
      expect(profile.displayName, 'Fixture Reader');
      expect(profile.createdAt, DateTime.utc(2026, 10, 1, 12));
    });

    test(
      'a signed-in device still sends registration with no bearer (S9-D3)',
      () async {
        final (repository, app) = await _repository();
        app.api.on('POST', registerPath, (_) => json(201, _profileBody()));

        await repository.register(_registration);

        expect(app.api.bearers('POST', registerPath), [null]);
      },
    );

    test('409 CONFLICT_EMAIL_ALREADY_REGISTERED is emailAlreadyRegistered, '
        'retryable with another email (K3)', () async {
      final (repository, app) = await _repository(signedIn: false);
      app.api.on(
        'POST',
        registerPath,
        (_) => json(409, envelope('CONFLICT_EMAIL_ALREADY_REGISTERED')),
      );

      final error = await _failure(repository.register(_registration));

      expect(error, const AppError(AppErrorCode.emailAlreadyRegistered));
      expect(error.message, 'An account with this email already exists.');
      expect(error.isRetryable, isTrue);
    });

    test('429 is rateLimited and 400 is validationFailed', () async {
      final (repository, app) = await _repository(signedIn: false);
      app.api.on(
        'POST',
        registerPath,
        (_) => json(429, envelope('RATE_LIMITED')),
      );
      expect(
        await _failure(repository.register(_registration)),
        const AppError(AppErrorCode.rateLimited),
      );
      app.api.on(
        'POST',
        registerPath,
        (_) => json(400, envelope('VALIDATION_FAILED')),
      );
      expect(
        await _failure(repository.register(_registration)),
        const AppError(AppErrorCode.validationFailed),
      );
      expect(app.api.count('POST', '/auth/refresh'), 0);
    });
  });

  group('the profile', () {
    test(
      'GET /auth/me carries the bearer and maps a null name as null',
      () async {
        final (repository, app) = await _repository();
        app.api.on(
          'GET',
          mePath,
          (_) => json(200, _profileBody(displayName: null)),
        );

        final profile = await repository.fetchProfile();

        expect(app.api.bearers('GET', mePath), ['Bearer access-1']);
        expect(profile.displayName, isNull);
        expect(profile.timezoneOffsetMinutes, 330);
      },
    );

    test(
      'PATCH sends only what changed and returns the stored profile',
      () async {
        final (repository, app) = await _repository();
        app.api.on(
          'PATCH',
          mePath,
          (_) => json(200, _profileBody(displayName: null)),
        );

        final saved = await repository.updateProfile(
          const ProfileUpdate(
            displayName: DisplayNameChange.clear(),
            timezoneOffsetMinutes: -180,
          ),
        );

        final request = app.api.requests.single;
        expect(request.data, {
          'display_name': null,
          'timezone_offset_minutes': -180,
        });
        expect(request.headers['Authorization'], 'Bearer access-1');
        expect(saved.displayName, isNull);
      },
    );

    final malformed = <String, Map<String, Object?>>{
      'a local created_at': {
        'data': {
          ...(_profileBody()['data']! as Map<String, Object?>),
          'created_at': '2026-10-01 12:00:00',
        },
      },
      'an offset out of range': {
        'data': {
          ...(_profileBody()['data']! as Map<String, Object?>),
          'timezone_offset_minutes': 900,
        },
      },
      'no email': {
        'data': {...(_profileBody()['data']! as Map<String, Object?>)}
          ..remove('email'),
      },
    };
    for (final MapEntry(key: name, value: body) in malformed.entries) {
      test('$name is internal', () async {
        final (repository, app) = await _repository();
        app.api.on('GET', mePath, (_) => json(200, body));

        expect(
          await _failure(repository.fetchProfile()),
          const AppError(AppErrorCode.internal),
        );
      });
    }
  });

  group('deletion (D6, D7)', () {
    test('DELETE carries the bearer and the password, and returns the '
        'receipt', () async {
      final (repository, app) = await _repository();
      app.api.on('DELETE', mePath, (_) => json(202, _receipt));

      final receipt = await repository.requestDeletion('fixture password');

      final request = app.api.requests.single;
      expect(request.data, {'password': 'fixture password'});
      expect(request.headers['Authorization'], 'Bearer access-1');
      expect(receipt.requestedAt, DateTime.utc(2026, 10, 11, 10));
      expect(receipt.purgeAfter, DateTime.utc(2026, 11, 10, 10));
    });

    test('a wrong password is invalidCredentials: no refresh, and the session '
        'stays (S8-D5)', () async {
      final (repository, app) = await _repository();
      app.api.on(
        'DELETE',
        mePath,
        (_) => json(401, envelope('AUTH_INVALID_CREDENTIALS')),
      );

      final error = await _failure(repository.requestDeletion('wrong'));

      expect(error, const AppError(AppErrorCode.invalidCredentials));
      expect(app.api.count('POST', '/auth/refresh'), 0);
      expect(
        app.container().read(activeSessionProvider).tokens?.accessToken,
        'access-1',
      );
      expect(app.store.stored, isNotNull);
    });

    test(
      'a receipt that does not say deletion_requested is internal',
      () async {
        final (repository, app) = await _repository();
        app.api.on(
          'DELETE',
          mePath,
          (_) => json(202, {
            'data': {
              ...(_receipt['data']! as Map<String, Object?>),
              'status': 'active',
            },
          }),
        );

        expect(
          await _failure(repository.requestDeletion('pw')),
          const AppError(AppErrorCode.internal),
        );
      },
    );

    test(
      'offline is offline: nothing was deleted, so retrying can help',
      () async {
        final (repository, app) = await _repository();
        app.api.on('DELETE', mePath, offline);

        final error = await _failure(repository.requestDeletion('pw'));

        expect(error, const AppError(AppErrorCode.offline));
        expect(error.isRetryable, isTrue);
      },
    );
  });
}
