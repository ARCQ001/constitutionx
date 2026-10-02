// Application shell tests — REQ-UIX-013, REQ-ENV-003, REQ-FE-002, REQ-FE-009,
// REQ-DS-006; ADR 0011 (Mobile).
//
// The app is built the way main builds it, through bootstrap, over a fake
// token store: signed in unless a test starts it signed out.

import 'package:constitutionx/core/config/app_config.dart';
import 'package:constitutionx/core/routing/app_router.dart';
import 'package:constitutionx/core/theme/app_theme.dart';
import 'package:constitutionx/features/articles/presentation/articles_screen.dart';
import 'package:constitutionx/features/auth/presentation/sign_in_screen.dart';
import 'package:constitutionx/main.dart';
import 'package:constitutionx/shared/gallery/component_gallery_screen.dart';
import 'package:flutter/foundation.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';

import '../support/fake_token_store.dart';

const _config = AppConfig(
  apiBaseUrl: 'https://api.example.test',
  environment: AppEnvironment.development,
);

Future<Widget> _app({bool signedIn = true}) async {
  final store = FakeTokenStore(
    stored: signedIn ? sessionOf('access-1', 'refresh-1') : null,
  );
  final overrides = await bootstrap(
    config: _config,
    store: store,
    clock: () => fixtureTime,
  );
  return ProviderScope(overrides: overrides, child: const ConstitutionXApp());
}

void main() {
  testWidgets('declares both light and dark themes (REQ-UIX-013)', (
    tester,
  ) async {
    await tester.pumpWidget(await _app());

    final app = tester.widget<MaterialApp>(find.byType(MaterialApp));
    expect(app.theme?.brightness, Brightness.light);
    expect(app.darkTheme?.brightness, Brightness.dark);
    expect(app.themeMode, ThemeMode.system);
  });

  testWidgets('both themes splash with InkRipple, which needs no runtime '
      'shader on the first tap (REQ-PERF-001)', (tester) async {
    await tester.pumpWidget(await _app());

    final app = tester.widget<MaterialApp>(find.byType(MaterialApp));
    expect(app.theme?.splashFactory, same(InkRipple.splashFactory));
    expect(app.darkTheme?.splashFactory, same(InkRipple.splashFactory));
  });

  testWidgets('ships without the debug banner (REQ-ENV-003)', (tester) async {
    await tester.pumpWidget(await _app());

    expect(
      tester
          .widget<MaterialApp>(find.byType(MaterialApp))
          .debugShowCheckedModeBanner,
      isFalse,
    );
  });

  testWidgets('a signed-in start routes to Articles (REQ-FE-009)', (
    tester,
  ) async {
    await tester.pumpWidget(await _app());
    await tester.pumpAndSettle();

    expect(find.byType(ArticlesScreen), findsOneWidget);
  });

  testWidgets('a signed-out start goes straight to sign-in, with no splash '
      'route (REQ-FE-009; ADR 0011)', (tester) async {
    await tester.pumpWidget(await _app(signedIn: false));
    await tester.pumpAndSettle();

    expect(find.byType(SignInScreen), findsOneWidget);
    expect(find.byType(ArticlesScreen), findsNothing);
  });

  testWidgets(
    'holds one ProviderScope, the single state solution (REQ-FE-002)',
    (tester) async {
      await tester.pumpWidget(await _app());
      await tester.pumpAndSettle();

      expect(find.byType(ProviderScope), findsOneWidget);
    },
  );

  testWidgets('keeps the router across rebuilds', (tester) async {
    final app = await _app();
    await tester.pumpWidget(app);
    await tester.pumpAndSettle();

    final first = tester
        .widget<MaterialApp>(find.byType(MaterialApp))
        .routerConfig;
    await tester.pumpWidget(app);
    await tester.pumpAndSettle();

    expect(
      tester.widget<MaterialApp>(find.byType(MaterialApp)).routerConfig,
      same(first),
    );
  });

  group('the component gallery (REQ-DS-006)', () {
    /// Renders the gallery with animations disabled.
    ///
    /// `pumpAndSettle` cannot be used here: the skeleton shimmer repeats
    /// forever by design, so nothing ever settles. Disabling animations is
    /// also the reduced-motion path REQ-A11Y-007 requires the components to
    /// honour, so this exercises it rather than working around it.
    Future<void> pumpGallery(WidgetTester tester) async {
      // No auth state: every visitor is signed out, and the gallery is public
      // in debug builds.
      final router = buildRouter();
      addTearDown(router.dispose);
      router.go(AppRoutes.gallery);

      await tester.pumpWidget(
        ProviderScope(
          child: MaterialApp.router(
            theme: AppTheme.light(),
            routerConfig: router,
            builder: (context, child) => MediaQuery(
              data: const MediaQueryData(disableAnimations: true),
              child: child!,
            ),
          ),
        ),
      );
      await tester.pump();
      await tester.pump(const Duration(milliseconds: 400));
    }

    testWidgets('is reachable in debug and renders every component', (
      tester,
    ) async {
      // Guarded because the route only exists in debug builds; `flutter test`
      // runs in debug, so this is the path that executes.
      expect(kDebugMode, isTrue);

      await pumpGallery(tester);

      expect(find.byType(ComponentGalleryScreen), findsOneWidget);
      expect(tester.takeException(), isNull);
    });

    testWidgets('opens from the Articles app bar in debug builds', (
      tester,
    ) async {
      final handle = tester.ensureSemantics();
      await tester.pumpWidget(await _app());
      await tester.pumpAndSettle();

      expect(find.bySemanticsLabel('Open component gallery'), findsOneWidget);
      await tester.tap(find.byIcon(Icons.palette_outlined));
      // The gallery's skeleton shimmer repeats forever, so pump a fixed span
      // rather than waiting for the tree to settle.
      await tester.pump();
      await tester.pump(const Duration(milliseconds: 500));

      expect(find.byType(ComponentGalleryScreen), findsOneWidget);
      handle.dispose();
    });

    testWidgets('scrolls through its sections without overflowing', (
      tester,
    ) async {
      await pumpGallery(tester);

      await tester.drag(find.byType(ListView).first, const Offset(0, -2000));
      await tester.pump();
      await tester.pump(const Duration(milliseconds: 400));

      expect(tester.takeException(), isNull);
    });
  });
}
