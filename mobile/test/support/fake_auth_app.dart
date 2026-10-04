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

import 'package:constitutionx/core/config/app_config.dart';
import 'package:constitutionx/core/network/api_client.dart';
import 'package:constitutionx/core/security/session_signal.dart';
import 'package:constitutionx/core/security/token_store.dart';
import 'package:constitutionx/features/articles/data/articles_remote_data_source.dart';
import 'package:constitutionx/main.dart';
import 'package:flutter/widgets.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_riverpod/misc.dart';
import 'package:flutter_test/flutter_test.dart';

import 'fake_api_adapter.dart';
import 'fake_token_store.dart';

const fakeConfig = AppConfig(
  apiBaseUrl: 'https://api.example.test',
  environment: AppEnvironment.development,
);

class FakeAuthApp {
  FakeAuthApp._(this.api, this.store, this.overrides);

  /// The app, signed in as `access-1` / `refresh-1` unless [signedIn] is
  /// false. [overrides] are added after the app's own.
  static Future<FakeAuthApp> start({
    bool signedIn = true,
    List<String>? log,
    List<Override> overrides = const [],
  }) async {
    final api = FakeApiAdapter(log)
      ..on('GET', articlesPath, (_) => json(200, noArticlesPage));
    final store = FakeTokenStore(
      stored: signedIn ? sessionOf('access-1', 'refresh-1') : null,
      log: log,
    );
    final startup = await bootstrap(
      config: fakeConfig,
      store: store,
      clock: () => fixtureTime,
    );
    return FakeAuthApp._(api, store, [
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
