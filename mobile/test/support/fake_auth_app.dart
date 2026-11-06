// The whole app over fakes: a scripted API and an in-memory token store.
//
// Built the way main builds it, through bootstrap, so startup, the redirect
// guard, the auth controller and the network layer are all real; only the
// transport and the secure storage are fakes. `api` and `store` are exposed so
// a test can script answers and check what was sent and stored, and `log`
// (shared by both) records their order.
//
// The API starts with no verified Articles: `GET /articles` answers an empty
// page until a test scripts it otherwise.

import 'package:constitutionx/core/cache/app_database.dart';
import 'package:constitutionx/core/config/app_config.dart';
import 'package:constitutionx/core/network/api_client.dart';
import 'package:constitutionx/core/security/session_signal.dart';
import 'package:constitutionx/core/security/token_store.dart';
import 'package:constitutionx/features/articles/data/articles_remote_data_source.dart';
import 'package:constitutionx/main.dart';
import 'package:drift/drift.dart' show DatabaseConnection;
import 'package:drift/native.dart';
import 'package:flutter/widgets.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_riverpod/misc.dart';
import 'package:flutter_test/flutter_test.dart';

import 'fake_api_adapter.dart';
import 'fake_token_store.dart';

/// A real in-memory SQLite database. Its query streams stop as soon as their
/// last listener goes, so no drift timer outlives a widget test.
AppDatabase memoryDatabase() => AppDatabase(
  DatabaseConnection(NativeDatabase.memory(), closeStreamsSynchronously: true),
);

const fakeConfig = AppConfig(
  apiBaseUrl: 'https://api.example.test',
  environment: AppEnvironment.development,
);

class FakeAuthApp {
  FakeAuthApp._(this.api, this.store, this.database, this.overrides);

  /// The app, signed in as `access-1` / `refresh-1` unless [signedIn] is
  /// false. [overrides] are added after the app's own.
  ///
  /// [access] replaces the fixture access token (a JWT from `jwtFor`, to sign
  /// in as an identifiable user). [database] is the app's local database: a
  /// fresh in-memory one unless a test passes its own (closed afterwards
  /// unless it is the test's).
  static Future<FakeAuthApp> start({
    bool signedIn = true,
    List<String>? log,
    List<Override> overrides = const [],
    String access = 'access-1',
    AppDatabase? database,
  }) async {
    final api = FakeApiAdapter(log)
      ..on('GET', articlesPath, (_) => json(200, noArticlesPage));
    final store = FakeTokenStore(
      stored: signedIn ? sessionOf(access, 'refresh-1') : null,
      log: log,
    );
    final db = database ?? memoryDatabase();
    if (database == null) addTearDown(db.close);
    final startup = await bootstrap(
      config: fakeConfig,
      store: store,
      clock: () => fixtureTime,
      database: db,
    );
    return FakeAuthApp._(api, store, db, [
      ...startup,
      apiClientProvider.overrideWith(
        (ref) => buildApiClient(
          config: ref.watch(appConfigProvider),
          session: ref.watch(activeSessionProvider),
          signal: ref.watch(sessionSignalProvider),
          debugLogging: false,
          adapter: api,
          clock: () => fixtureTime,
        ),
      ),
      ...overrides,
    ]);
  }

  final FakeApiAdapter api;
  final FakeTokenStore store;
  final AppDatabase database;
  final List<Override> overrides;

  Widget get widget =>
      ProviderScope(overrides: overrides, child: const ConstitutionXApp());

  /// A container with the app's providers, for tests without widgets.
  ProviderContainer container() {
    final container = ProviderContainer(overrides: overrides);
    addTearDown(container.dispose);
    return container;
  }
}
