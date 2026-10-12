// The auth controller — REQ-FE-006, REQ-CACHE-010; ADR 0011 (Mobile, D13,
// D14, D17); Stage 10 decisions S10-D2 to S10-D5 and S10-D10.
//
// Startup runs through main's bootstrap. Everything after it uses the app's
// real providers over a scripted API and an in-memory store, and "purged"
// means the real user-scoped provider, Articles', is back to Initial.

import 'package:constitutionx/core/errors/app_error.dart';
import 'package:constitutionx/core/security/session_signal.dart';
import 'package:constitutionx/core/security/session_tokens.dart';
import 'package:constitutionx/core/security/token_store.dart';
import 'package:constitutionx/features/home/application/home_controller.dart';
import 'package:constitutionx/features/progress/application/progress_controller.dart';
import 'package:constitutionx/features/quiz/application/quiz_list_controller.dart';
import 'package:constitutionx/features/quiz/application/quiz_session_controller.dart';
import 'package:constitutionx/features/articles/data/articles_remote_data_source.dart';
import 'package:constitutionx/features/articles/application/articles_controller.dart';
import 'package:constitutionx/features/auth/application/auth_controller.dart';
import 'package:constitutionx/features/auth/application/auth_state.dart';
import 'package:constitutionx/features/auth/application/auth_use_cases.dart';
import 'package:constitutionx/features/auth/domain/auth_repository.dart';
import 'package:constitutionx/features/auth/domain/credentials.dart';
import 'package:constitutionx/features/learn/application/learn_controller.dart';
import 'package:constitutionx/features/profile/application/profile_controller.dart';
import 'package:constitutionx/main.dart';
import 'package:constitutionx/shared/models/view_state.dart';
import 'package:dio/dio.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';

import '../../../support/fake_api_adapter.dart';
import '../../../support/fake_auth_app.dart';
import '../../../support/fake_token_store.dart';

const _signedIn = AuthState.signedIn();
const _signedOut = AuthState.signedOut();
final _credentials = Credentials(email: 'a@example.test', password: 'pw');

/// The app's container after startup with [store] at time [now].
Future<ProviderContainer> _started(FakeTokenStore store, DateTime now) async {
  final container = ProviderContainer(
    overrides: await bootstrap(
      config: fakeConfig,
      store: store,
      clock: () => now,
    ),
  );
  addTearDown(container.dispose);
  return container;
}

/// Loads Articles, so there is user-scoped state for a session's end to purge.
Future<void> _loadArticles(ProviderContainer container) async {
  await container.read(articlesControllerProvider.notifier).load();
  expect(container.read(articlesControllerProvider), isA<ViewEmpty<Object?>>());
}

void _expectPurged(ProviderContainer container) => expect(
  container.read(articlesControllerProvider),
  isA<ViewInitial<Object?>>(),
);

class _DiscardingSignIn implements SignIn {
  @override
  Future<TokenUpdate> call(Credentials c, {CancelToken? cancelToken}) async =>
      TokenUpdate.discarded;
}

class _BrokenRepository implements AuthRepository {
  @override
  Future<SessionTokens> signIn(Credentials c, {CancelToken? cancelToken}) =>
      throw UnimplementedError();

  @override
  Future<SessionTokens> cancelDeletion(
    Credentials c, {
    CancelToken? cancelToken,
  }) => throw UnimplementedError();

  @override
  Future<void> signOut(SessionTokens tokens) => throw StateError('a defect');

  @override
  Future<void> discard(SessionTokens tokens) => throw UnimplementedError();
}

void main() {
  group('startup (S10-D3; S9-D6)', () {
    final session = sessionOf('access-1', 'refresh-1');

    for (final (name, now) in [
      ('a valid session', fixtureTime),
      ('an expired access token', fixtureTime.add(const Duration(hours: 1))),
    ]) {
      test('$name starts signed in', () async {
        final container = await _started(FakeTokenStore(stored: session), now);

        expect(container.read(authControllerProvider), _signedIn);
      });
    }

    test('an expired refresh token starts signed out, and is cleared from '
        'memory and storage so it is never sent', () async {
      final store = FakeTokenStore(stored: session);
      final container = await _started(store, session.refreshExpiresAt);

      expect(container.read(authControllerProvider), _signedOut);
      expect(container.read(activeSessionProvider).tokens, isNull);
      expect((store.stored, store.clears), (null, 1));
    });

    test('an expired one that storage cannot remove still starts signed out, '
        'held nowhere in memory', () async {
      final store = FakeTokenStore(stored: session)..failClears = true;
      final now = session.refreshExpiresAt.add(const Duration(days: 1));
      final container = await _started(store, now);

      expect(container.read(authControllerProvider), _signedOut);
      expect(container.read(activeSessionProvider).tokens, isNull);
      expect(store.stored, session); // left for the next start to retry
    });

    test('nothing stored, or a store that cannot be read, starts signed out '
        'and deletes nothing', () async {
      final empty = FakeTokenStore();
      final unreadable = FakeTokenStore(stored: session)..failReads = true;

      for (final store in [empty, unreadable]) {
        final container = await _started(store, fixtureTime);
        expect(container.read(authControllerProvider), _signedOut);
        expect(store.clears, 0);
      }
      expect(unreadable.stored, session);
    });
  });

  group('sign-in', () {
    test('a stored session signs in', () async {
      final app = await FakeAuthApp.start(signedIn: false);
      app.api.on('POST', '/auth/login', (_) => json(200, tokenPair('a', 'r')));
      final container = app.container();

      final update = await container
          .read(authControllerProvider.notifier)
          .signIn(_credentials);

      expect(update, TokenUpdate.stored);
      expect(container.read(authControllerProvider), _signedIn);
      expect(app.store.stored?.accessToken, 'a');
    });

    test('one storage cannot keep is held for this run, still signed in '
        '(S9-D6)', () async {
      final app = await FakeAuthApp.start(signedIn: false);
      app.store.failWrites = true;
      app.api.on('POST', '/auth/login', (_) => json(200, tokenPair('a', 'r')));
      final container = app.container();

      final update = await container
          .read(authControllerProvider.notifier)
          .signIn(_credentials);

      expect(update, TokenUpdate.heldInMemory);
      expect(container.read(authControllerProvider), _signedIn);
      expect(container.read(activeSessionProvider).tokens?.accessToken, 'a');
      expect(app.store.stored, isNull);
    });

    test('a discarded one stays signed out (S10-D10)', () async {
      final app = await FakeAuthApp.start(
        signedIn: false,
        overrides: [signInProvider.overrideWithValue(_DiscardingSignIn())],
      );
      final container = app.container();

      final update = await container
          .read(authControllerProvider.notifier)
          .signIn(_credentials);

      expect(update, TokenUpdate.discarded);
      expect(container.read(authControllerProvider), _signedOut);
    });

    test('a refused one stays signed out and throws its error', () async {
      final app = await FakeAuthApp.start(signedIn: false);
      app.api.on(
        'POST',
        '/auth/login',
        (_) => json(401, envelope('AUTH_INVALID_CREDENTIALS')),
      );
      final container = app.container();

      await expectLater(
        container.read(authControllerProvider.notifier).signIn(_credentials),
        throwsA(const AppError(AppErrorCode.invalidCredentials)),
      );
      expect(container.read(authControllerProvider), _signedOut);
    });
  });

  group('sign-out clears this device and purges user data whatever the '
      'server answers (D14; REQ-CACHE-010; S10-D4)', () {
    for (final (name, route) in <(String, FakeRoute)>[
      ('204', (_) => json(204, null)),
      ('503', (_) => json(503, envelope('UPSTREAM_UNAVAILABLE'))),
      ('offline', offline),
      (
        '401, then a refused refresh',
        (_) => json(401, envelope('AUTH_SESSION_EXPIRED')),
      ),
    ]) {
      test(name, () async {
        final app = await FakeAuthApp.start();
        app.api
          ..on('POST', '/auth/logout', route)
          ..on(
            'POST',
            '/auth/refresh',
            (_) => json(401, envelope('AUTH_SESSION_EXPIRED')),
          );
        final container = app.container();
        await _loadArticles(container);

        await container.read(authControllerProvider.notifier).signOut();

        final [load, logout, ...] = app.api.requests;
        expect(load.path, articlesPath);
        expect(logout.path, '/auth/logout');
        expect(logout.headers['Authorization'], 'Bearer access-1');
        expect(logout.data, {'refresh_token': 'refresh-1'});
        expect(container.read(authControllerProvider), _signedOut);
        expect(container.read(activeSessionProvider).tokens, isNull);
        expect(app.store.stored, isNull);
        _expectPurged(container);
      });
    }

    test('an expired access token is refreshed and the logout retried; the '
        'retry still names the old refresh token, whose successor the server '
        'revokes (S7-D9)', () async {
      final log = <String>[];
      final app = await FakeAuthApp.start(log: log);
      final answers = [
        json(401, envelope('AUTH_SESSION_EXPIRED')),
        json(204, null),
      ];
      app.api
        ..on('POST', '/auth/logout', (_) => answers.removeAt(0))
        ..on(
          'POST',
          '/auth/refresh',
          (_) => json(200, tokenPair('a-2', 'r-2')),
        );

      await app.container().read(authControllerProvider.notifier).signOut();

      expect(log.where((e) => !e.startsWith('store')), [
        'POST /auth/logout Bearer access-1',
        'POST /auth/refresh no bearer',
        'POST /auth/logout Bearer a-2',
      ]);
      expect(app.api.requests.last.data, {'refresh_token': 'refresh-1'});
      expect(app.store.stored, isNull);
    });

    test('storage that cannot remove the copy still signs out', () async {
      final app = await FakeAuthApp.start();
      app.api.on('POST', '/auth/logout', (_) => json(204, null));
      app.store.failClears = true;
      final container = app.container();

      await container.read(authControllerProvider.notifier).signOut();

      expect(container.read(authControllerProvider), _signedOut);
      expect(container.read(activeSessionProvider).tokens, isNull);
    });

    test('a defect still signs out here, then surfaces', () async {
      final app = await FakeAuthApp.start(
        overrides: [
          authRepositoryProvider.overrideWithValue(_BrokenRepository()),
        ],
      );
      final container = app.container();
      await _loadArticles(container);

      await expectLater(
        container.read(authControllerProvider.notifier).signOut(),
        throwsStateError,
      );
      expect(container.read(authControllerProvider), _signedOut);
      expect(app.store.stored, isNull);
      _expectPurged(container);
    });
  });

  test('a forced sign-out from the network layer signs out and purges '
      '(D17)', () async {
    final app = await FakeAuthApp.start();
    final container = app.container();
    expect(container.read(authControllerProvider), _signedIn);
    await _loadArticles(container);

    container.read(sessionSignalProvider).forceSignOut();
    await Future<void>.value(); // the signal is delivered as a microtask

    expect(container.read(authControllerProvider), _signedOut);
    _expectPurged(container);
  });

  test('this feature lists no user-scoped provider itself; the composition '
      'root lists every user-scoped controller (S10-D5)', () async {
    final bare = ProviderContainer();
    addTearDown(bare.dispose);
    final app = await FakeAuthApp.start();

    expect(bare.read(userScopedProvidersProvider), isEmpty);
    expect(app.container().read(userScopedProvidersProvider), [
      articlesControllerProvider,
      learnControllerProvider,
      profileControllerProvider,
      progressControllerProvider,
      quizListControllerProvider,
      quizSessionControllerProvider,
      homeControllerProvider,
    ]);
  });

  test('"Sign in" from an error ends the session here, with no server call, '
      'and purges (ADR 0007; D13)', () async {
    final app = await FakeAuthApp.start();
    final container = app.container();
    await _loadArticles(container);

    await container.read(authControllerProvider.notifier).endSession();

    expect(container.read(authControllerProvider), _signedOut);
    expect(app.store.stored, isNull);
    // Only the load that made the state to purge: ending sent nothing.
    expect([for (final r in app.api.requests) r.path], [articlesPath]);
    _expectPurged(container);
  });
}
