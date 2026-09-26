/// ConstitutionX — application entry point.
///
/// Phase 1 establishes the Flutter architecture and the design system: the
/// token-driven theme (section 28), GoRouter with a single redirect guard
/// (REQ-FE-009) and Riverpod as the only state solution (REQ-FE-002).
library;

import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import 'core/config/app_config.dart';
import 'core/routing/app_router.dart';
import 'core/theme/app_theme.dart';

void main() {
  runApp(
    // The single ProviderScope for the app — REQ-FE-002.
    ProviderScope(child: ConstitutionXApp(config: AppConfig.fromEnvironment())),
  );
}

class ConstitutionXApp extends StatefulWidget {
  const ConstitutionXApp({required this.config, super.key});

  final AppConfig config;

  @override
  State<ConstitutionXApp> createState() => _ConstitutionXAppState();
}

class _ConstitutionXAppState extends State<ConstitutionXApp> {
  // Built once and held: rebuilding the router would reset the navigation
  // stack on every parent rebuild.
  late final router = buildRouter();

  @override
  Widget build(BuildContext context) {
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
