/// ConstitutionX — application entry point.
///
/// Phase 1 establishes the Flutter architecture and the design system: the
/// token-driven theme (section 28), GoRouter with a single redirect guard
/// (REQ-FE-009) and Riverpod as the only state solution (REQ-FE-002).
///
/// Phase 4 reads the stored session before the first frame, so the guard
/// knows at once whether to show sign-in, and there is no splash route
/// (ADR 0011, Mobile).
library;

import 'package:drift_flutter/drift_flutter.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_riverpod/misc.dart';

import 'core/cache/app_database.dart';
import 'core/cache/database_provider.dart';
import 'core/cache/local_user_data.dart';
import 'core/config/app_config.dart';
import 'core/network/api_client.dart';
import 'core/routing/app_router.dart';
import 'core/security/token_store.dart';
import 'core/theme/app_theme.dart';
import 'features/articles/application/articles_controller.dart';
import 'features/auth/application/auth_controller.dart';
import 'features/auth/application/auth_state.dart';
import 'features/auth/application/auth_use_cases.dart';
import 'features/home/application/home_controller.dart';
import 'features/learn/application/learn_controller.dart';
import 'features/profile/application/profile_controller.dart';
import 'features/progress/application/progress_controller.dart';
import 'features/quiz/application/quiz_list_controller.dart';
import 'features/quiz/application/quiz_session_controller.dart';
import 'core/config/server_address.dart';

Future<void> main() async {
  WidgetsFlutterBinding.ensureInitialized();
  final config = await withSavedServer(AppConfig.fromEnvironment());
  final overrides = await bootstrap(config: config);
  runApp(
    // The single ProviderScope for the app — REQ-FE-002.
    ProviderScope(overrides: overrides, child: const ConstitutionXApp()),
  );
}

/// What the app needs before its first frame: the configuration (S9-D11), the
/// restored session, the local database (section 31), and the user-scoped
/// providers a session's end resets (REQ-CACHE-010; S10-D5).
///
/// [database] defaults to the app's SQLite file in its documents directory,
/// opened when first used (so startup never waits on it); tests pass a database
/// of their own.
///
/// A stored session whose refresh token has expired by this device's clock is
/// cleared, so it is never sent (S10-D3). A store that cannot be read starts
/// signed out and keeps what it holds (S9-D6).
Future<List<Override>> bootstrap({
  required AppConfig config,
  TokenStore store = const SecureTokenStore(),
  DateTime Function() clock = DateTime.now,
  AppDatabase? database,
}) async {
  final session = ActiveSession(store);
  final restored = await session.restore();
  if (restored != null && !restored.refreshExpiresAt.isAfter(clock())) {
    await EndSession(session)();
  }
  return [
    appConfigProvider.overrideWithValue(config),
    activeSessionProvider.overrideWithValue(session),
    appDatabaseProvider.overrideWith((ref) {
      if (database != null) return database;
      final opened = AppDatabase(driftDatabase(name: 'constitutionx'));
      ref.onDispose(opened.close);
      return opened;
    }),
    localUserDataProvider.overrideWith(
      (ref) => DatabaseLocalUserData(ref.watch(appDatabaseProvider)),
    ),
    userScopedProvidersProvider.overrideWithValue([
      articlesControllerProvider,
      learnControllerProvider,
      profileControllerProvider,
      progressControllerProvider,
      quizListControllerProvider,
      quizSessionControllerProvider,
      homeControllerProvider,
    ]),
  ];
}

class ConstitutionXApp extends ConsumerStatefulWidget {
  const ConstitutionXApp({super.key});

  @override
  ConsumerState<ConstitutionXApp> createState() => _ConstitutionXAppState();
}

class _ConstitutionXAppState extends ConsumerState<ConstitutionXApp> {
  // What the router's guard reads, kept current in build.
  late final _auth = ValueNotifier<AuthState>(ref.read(authControllerProvider));

  // Built once and held: rebuilding the router would reset the navigation
  // stack on every parent rebuild.
  late final router = buildRouter(auth: _auth);

  @override
  void dispose() {
    router.dispose();
    _auth.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    ref.listen(authControllerProvider, (_, next) => _auth.value = next);
    return MaterialApp.router(
      title: 'ConstitutionX',
      debugShowCheckedModeBanner: false,
      routerConfig: router,
      // Mode-aware from day one (REQ-UIX-013). Both themes are complete and
      // contrast-verified; the device setting chooses between them.
      theme: AppTheme.light(),
      darkTheme: AppTheme.dark(),
      themeMode: ThemeMode.system,
    );
  }
}
