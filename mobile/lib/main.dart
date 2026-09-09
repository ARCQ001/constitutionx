/// ConstitutionX — application entry point.
///
/// Phase 0 establishes the repository layout, configuration and quality gates.
/// The design system (section 28), routing (GoRouter), state management
/// (Riverpod) and the first real screens arrive in Phase 1 (section 42); this
/// bootstrap deliberately builds no product UI before those exist.
library;

import 'package:flutter/material.dart';

import 'core/config/app_config.dart';

void main() {
  runApp(ConstitutionXApp(config: AppConfig.fromEnvironment()));
}

/// The root widget. Phase 1 replaces the home with the routed application.
class ConstitutionXApp extends StatelessWidget {
  const ConstitutionXApp({required this.config, super.key});

  final AppConfig config;

  @override
  Widget build(BuildContext context) {
    return MaterialApp(
      title: 'ConstitutionX',
      debugShowCheckedModeBanner: false,
      // Mode-aware from day one — REQ-UIX-013. The token-driven theme replaces
      // these defaults in Phase 1.
      theme: ThemeData(
        colorSchemeSeed: const Color(0xFF1B4965),
        brightness: Brightness.light,
      ),
      darkTheme: ThemeData(
        colorSchemeSeed: const Color(0xFF1B4965),
        brightness: Brightness.dark,
      ),
      home: const _BootstrapScreen(),
    );
  }
}

class _BootstrapScreen extends StatelessWidget {
  const _BootstrapScreen();

  @override
  Widget build(BuildContext context) {
    final textTheme = Theme.of(context).textTheme;
    return Scaffold(
      body: SafeArea(
        child: Center(
          child: Padding(
            padding: const EdgeInsets.all(24),
            child: Column(
              mainAxisSize: MainAxisSize.min,
              children: [
                Semantics(
                  header: true,
                  child: Text('ConstitutionX', style: textTheme.headlineMedium),
                ),
                const SizedBox(height: 8),
                Text(
                  'Understand the Constitution of India.',
                  style: textTheme.bodyLarge,
                  textAlign: TextAlign.center,
                ),
              ],
            ),
          ),
        ),
      ),
    );
  }
}
