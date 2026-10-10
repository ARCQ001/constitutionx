// Articles' "Sign out" action — REQ-CACHE-010, REQ-A11Y-003; ADR 0011 (D14);
// Stage 10 decisions S10-D4, S10-D5 and S10-D9.
//
// Split from articles_screen_test.dart, which these tests would take past the
// 400-line limit (REQ-ARCH-003; S10-D12). They run the whole app over fakes,
// so confirming really sends logout and the guard really shows sign-in.

import 'dart:async';

import 'package:constitutionx/core/theme/app_spacing.dart';
import 'package:constitutionx/features/articles/application/articles_controller.dart';
import 'package:constitutionx/features/articles/data/articles_remote_data_source.dart';
import 'package:constitutionx/features/articles/presentation/articles_screen.dart';
import 'package:constitutionx/features/auth/presentation/sign_in_screen.dart';
import 'package:constitutionx/main.dart';
import 'package:constitutionx/shared/components/app_button.dart';
import 'package:constitutionx/shared/models/view_state.dart';
import 'package:dio/dio.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';

import '../support/fake_api_adapter.dart';
import '../support/fake_auth_app.dart';

final _signOut = find.byIcon(Icons.logout);
final _confirm = find.widgetWithText(AppButton, 'Sign out');

Future<FakeAuthApp> _signedIn(WidgetTester tester, FakeRoute logout) async {
  final app = await FakeAuthApp.start();
  app.api.on('POST', '/auth/logout', logout);
  await tester.pumpWidget(app.widget);
  await tester.pumpAndSettle();
  return app;
}

ProviderContainer _container(WidgetTester tester) =>
    ProviderScope.containerOf(tester.element(find.byType(ConstitutionXApp)));

void main() {
  testWidgets('"Sign out" asks first, and Cancel keeps the session', (
    tester,
  ) async {
    final handle = tester.ensureSemantics();
    final app = await _signedIn(tester, (_) => json(204, null));

    expect(find.bySemanticsLabel('Sign out'), findsOneWidget);
    final size = tester.getSize(
      find.ancestor(of: _signOut, matching: find.byType(AppIconButton)),
    );
    expect(size.height, greaterThanOrEqualTo(AppTouchTarget.minimum));
    expect(size.width, greaterThanOrEqualTo(AppTouchTarget.minimum));

    await tester.tap(_signOut);
    await tester.pumpAndSettle();
    expect(find.text('Sign out?'), findsOneWidget);
    expect(
      find.text("You'll need to sign in again to use ConstitutionX."),
      findsOneWidget,
    );
    await tester.tap(find.widgetWithText(AppButton, 'Cancel'));
    await tester.pumpAndSettle();

    expect(find.byType(ArticlesScreen), findsOneWidget);
    expect(app.store.stored?.accessToken, 'access-1');
    // Only the list's own load: Cancel sent nothing.
    expect([for (final r in app.api.requests) r.path], [articlesPath]);
    handle.dispose();
  });

  testWidgets('confirming sends logout with the session, then signs out, '
      "forgets the user's data and shows sign-in (D14; REQ-CACHE-010)", (
    tester,
  ) async {
    final app = await _signedIn(tester, (_) => json(204, null));
    final articles = _container(tester).read(articlesControllerProvider);
    expect(articles, isA<ViewEmpty<Object?>>()); // loaded: user-scoped state

    await tester.tap(_signOut);
    await tester.pumpAndSettle();
    await tester.tap(_confirm);
    await tester.pumpAndSettle();

    final [load, logout] = app.api.requests;
    expect(load.path, articlesPath);
    expect(logout.path, '/auth/logout');
    expect(logout.headers['Authorization'], 'Bearer access-1');
    expect(logout.data, {'refresh_token': 'refresh-1'});
    expect(find.byType(SignInScreen), findsOneWidget);
    expect(app.store.stored, isNull);
    expect(
      _container(tester).read(articlesControllerProvider),
      isA<ViewInitial<Object?>>(),
    );
  });

  for (final (name, route) in <(String, FakeRoute)>[
    ('offline', offline),
    ('503', (_) => json(503, envelope('UPSTREAM_UNAVAILABLE'))),
  ]) {
    testWidgets('a failed logout ($name) still signs out here (S10-D4)', (
      tester,
    ) async {
      final app = await _signedIn(tester, route);

      await tester.tap(_signOut);
      await tester.pumpAndSettle();
      await tester.tap(_confirm);
      await tester.pumpAndSettle();

      expect(app.api.count('POST', '/auth/logout'), 1);
      expect(find.byType(SignInScreen), findsOneWidget);
      expect(app.store.stored, isNull);
    });
  }

  testWidgets('the action is disabled while logout is out (S10-D4)', (
    tester,
  ) async {
    final answer = Completer<ResponseBody>();
    await _signedIn(tester, (_) => answer.future);

    await tester.tap(_signOut);
    await tester.pumpAndSettle();
    await tester.tap(_confirm);
    await tester.pump();
    await tester.pump();

    final action = tester.widget<AppIconButton>(
      find.ancestor(of: _signOut, matching: find.byType(AppIconButton)),
    );
    expect(action.onPressed, isNull);
    expect(find.byType(ArticlesScreen), findsOneWidget); // still signed in

    answer.complete(json(204, null));
    await tester.pumpAndSettle();
    expect(find.byType(SignInScreen), findsOneWidget);
  });
}
