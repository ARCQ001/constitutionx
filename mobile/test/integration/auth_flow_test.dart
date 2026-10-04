// The auth flow end to end — section 36.3 (integration); REQ-FE-006,
// REQ-FE-009, REQ-CACHE-010; ADR 0011 (Mobile, D17, F7).
//
// The whole app runs over a scripted API and an in-memory store: startup,
// the guard, the screens, the auth controller and the network layer are all
// real. One log records requests and storage in order. In Phase 4 logout is
// the only authenticated call (F7), so it carries the refresh-and-retry path;
// the refused-refresh case also sends a direct request through the app's own
// client, as Phase 5's content calls will.

import 'package:constitutionx/core/network/api_client.dart';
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

final _signIn = find.widgetWithText(AppButton, 'Sign in');

Future<FakeAuthApp> _run(
  WidgetTester tester, {
  required bool signedIn,
  required List<String> log,
}) async {
  final app = await FakeAuthApp.start(signedIn: signedIn, log: log);
  await tester.pumpWidget(app.widget);
  await tester.pumpAndSettle();
  return app;
}

ProviderContainer _container(WidgetTester tester) =>
    ProviderScope.containerOf(tester.element(find.byType(ConstitutionXApp)));

Future<void> _signInAs(WidgetTester tester, String email) async {
  await tester.enterText(find.byType(TextField).at(0), email);
  await tester.enterText(find.byType(TextField).at(1), 'pw');
  await tester.tap(_signIn);
  await tester.pumpAndSettle();
}

Future<void> _signOut(WidgetTester tester) async {
  await tester.tap(find.byIcon(Icons.logout));
  await tester.pumpAndSettle();
  await tester.tap(find.widgetWithText(AppButton, 'Sign out'));
  await tester.pumpAndSettle();
}

void main() {
  testWidgets('a signed-out user signs in and lands on Articles; the session '
      'is stored before it is used', (tester) async {
    final log = <String>[];
    final app = await _run(tester, signedIn: false, log: log);
    app.api.on(
      'POST',
      '/auth/login',
      (_) => json(200, tokenPair('a-2', 'r-2')),
    );
    expect(find.byType(SignInScreen), findsOneWidget);

    await _signInAs(tester, 'a@example.test');

    expect(find.byType(ArticlesScreen), findsOneWidget);
    expect(log, [
      'store.read',
      'POST /auth/login no bearer',
      'store.write',
      'GET $articlesPath Bearer a-2',
    ]);
    expect(app.store.stored?.accessToken, 'a-2');
  });

  testWidgets('an expired access token is refreshed once and the logout '
      'retried with the new one; then the user is signed out (F7)', (
    tester,
  ) async {
    final log = <String>[];
    final app = await _run(tester, signedIn: true, log: log);
    final answers = [
      json(401, envelope('AUTH_SESSION_EXPIRED')),
      json(204, null),
    ];
    app.api
      ..on('POST', '/auth/logout', (_) => answers.removeAt(0))
      ..on('POST', '/auth/refresh', (_) => json(200, tokenPair('a-2', 'r-2')));

    await _signOut(tester);

    expect(log.take(2), ['store.read', 'GET $articlesPath Bearer access-1']);
    expect(log.skip(2), [
      'POST /auth/logout Bearer access-1',
      'POST /auth/refresh no bearer',
      'store.write',
      'POST /auth/logout Bearer a-2',
      'store.clear',
    ]);
    expect(find.byType(SignInScreen), findsOneWidget);
    expect(app.store.stored, isNull);
  });

  testWidgets('a refused refresh signs the user out, and the guard shows '
      'sign-in (D17)', (tester) async {
    final log = <String>[];
    final app = await _run(tester, signedIn: true, log: log);
    app.api
      ..on(
        'GET',
        '/auth/me',
        (_) => json(401, envelope('AUTH_SESSION_EXPIRED')),
      )
      ..on(
        'POST',
        '/auth/refresh',
        (_) => json(401, envelope('AUTH_SESSION_EXPIRED')),
      );
    expect(find.byType(ArticlesScreen), findsOneWidget);

    final request = _container(
      tester,
    ).read(apiClientProvider).get<Object?>('/auth/me');
    final failed = expectLater(request, throwsA(isA<DioException>()));
    await tester.pump(Duration.zero); // Dio's zero-delay steps: no time passes
    await failed;
    await tester.pumpAndSettle();

    expect(find.byType(SignInScreen), findsOneWidget);
    expect(app.store.stored, isNull);
    expect(app.api.count('GET', '/auth/me'), 1); // never retried
  });

  testWidgets("sign-out purges the user's data: the next session starts "
      'Articles afresh (REQ-CACHE-010)', (tester) async {
    final log = <String>[];
    final app = await _run(tester, signedIn: true, log: log);
    app.api
      ..on('POST', '/auth/logout', (_) => json(204, null))
      ..on('POST', '/auth/login', (_) => json(200, tokenPair('a-2', 'r-2')));
    ViewState<Object?> articles() =>
        _container(tester).read(articlesControllerProvider);
    expect(articles(), isA<ViewEmpty<Object?>>()); // loaded for this user

    await _signOut(tester);
    expect(articles(), isA<ViewInitial<Object?>>());

    await _signInAs(tester, 'b@example.test');
    expect(find.byType(ArticlesScreen), findsOneWidget);
    expect(articles(), isA<ViewEmpty<Object?>>()); // loaded again, afresh
  });
}
