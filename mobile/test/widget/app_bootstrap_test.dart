// Bootstrap widget test — verifies the Phase 0 app shell builds and is
// reachable by a screen reader (REQ-A11Y-004, REQ-A11Y-008).

import 'package:constitutionx/core/config/app_config.dart';
import 'package:constitutionx/main.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

const _config = AppConfig(
  apiBaseUrl: 'https://api.example.test',
  environment: AppEnvironment.development,
);

void main() {
  testWidgets('renders the product name and purpose', (tester) async {
    await tester.pumpWidget(const ConstitutionXApp(config: _config));

    expect(find.text('ConstitutionX'), findsOneWidget);
    expect(find.text('Understand the Constitution of India.'), findsOneWidget);
  });

  testWidgets('exposes the title as a semantic header', (tester) async {
    final handle = tester.ensureSemantics();
    await tester.pumpWidget(const ConstitutionXApp(config: _config));

    expect(
      tester.getSemantics(find.text('ConstitutionX')),
      matchesSemantics(label: 'ConstitutionX', isHeader: true),
    );
    handle.dispose();
  });

  testWidgets('declares both light and dark themes (REQ-UIX-013)', (
    tester,
  ) async {
    await tester.pumpWidget(const ConstitutionXApp(config: _config));

    final app = tester.widget<MaterialApp>(find.byType(MaterialApp));
    expect(app.theme?.brightness, Brightness.light);
    expect(app.darkTheme?.brightness, Brightness.dark);
  });

  testWidgets('ships without the debug banner (REQ-ENV-003)', (tester) async {
    await tester.pumpWidget(const ConstitutionXApp(config: _config));

    expect(
      tester
          .widget<MaterialApp>(find.byType(MaterialApp))
          .debugShowCheckedModeBanner,
      isFalse,
    );
  });
}
