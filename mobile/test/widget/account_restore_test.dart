// Restoring an account whose deletion is pending — section 47.1; ADR 0011 (K2,
// S9-D3); REQ-FE-005, REQ-FE-007, REQ-ERR-003; REQ-A11Y-003/005.
//
// The whole app over a scripted API, signed out. A correct sign-in to such an
// account offers restoring it; nothing is sent until the user confirms. The
// same credentials, from the fields only, go to `POST /auth/deletion/cancel`
// with no bearer, and only the freshly issued tokens are kept. Past the window
// the offer goes; a failure a retry could fix keeps it; and a retry after a
// lost answer, finding the account already active, signs in instead. No real
// account is touched.

import 'package:constitutionx/core/routing/app_router.dart';
import 'package:constitutionx/features/articles/presentation/articles_screen.dart';
import 'package:constitutionx/features/auth/application/sign_in_controller.dart';
import 'package:constitutionx/features/auth/data/auth_remote_data_source.dart';
import 'package:constitutionx/features/auth/presentation/sign_in_screen.dart';
import 'package:constitutionx/shared/components/app_button.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

import '../support/fake_api_adapter.dart';
import '../support/fake_auth_app.dart';
import '../support/part_iii_api.dart';

const _email = 'pending@example.test';
const _secret = 'fixture password';
const _offer = 'Restore my account';

Future<FakeAuthApp> _start(
  WidgetTester tester, {
  Brightness brightness = Brightness.light,
  double textScale = 1,
  double width = 412,
}) async {
  tester.platformDispatcher.platformBrightnessTestValue = brightness;
  tester.platformDispatcher.textScaleFactorTestValue = textScale;
  addTearDown(tester.platformDispatcher.clearAllTestValues);
  tester.view
    ..physicalSize = Size(width * 3, 2400)
    ..devicePixelRatio = 3;
  addTearDown(tester.view.reset);
  final app = await FakeAuthApp.start(signedIn: false);
  scriptPartIII(app.api);
  app.api.on(
    'POST',
    loginPath,
    (_) => json(403, envelope('FORBIDDEN_ACCOUNT_DELETION_PENDING')),
  );
  await tester.pumpWidget(app.widget);
  await tester.pumpAndSettle();
  return app;
}

Future<void> _signIn(WidgetTester tester) async {
  await tester.enterText(find.byType(TextField).at(0), _email);
  await tester.enterText(find.byType(TextField).at(1), _secret);
  await _tap(tester, find.widgetWithText(AppButton, 'Sign in'));
}

Future<void> _tap(WidgetTester tester, Finder finder) async {
  await tester.ensureVisible(finder);
  await tester.tap(finder);
  await tester.pumpAndSettle();
}

Future<void> _restoreConfirmed(WidgetTester tester) async {
  await _tap(tester, find.widgetWithText(AppButton, _offer));
  await _tap(tester, find.widgetWithText(AppButton, 'Restore'));
}

List<String> _paths(FakeAuthApp app) => [
  for (final r in app.api.requests) r.path,
];

void main() {
  testWidgets('a pending account is offered restoring, explained, and nothing '
      'is sent until it is confirmed', (tester) async {
    final app = await _start(tester);

    await _signIn(tester);

    expect(
      find.text("This account is scheduled for deletion and can't be used."),
      findsOneWidget,
    );
    expect(find.textContaining('Within 30 days'), findsOneWidget);
    expect(find.widgetWithText(AppButton, _offer), findsOneWidget);
    await _tap(tester, find.widgetWithText(AppButton, _offer));
    expect(find.text('Restore your account?'), findsOneWidget);
    await _tap(tester, find.widgetWithText(AppButton, 'Cancel'));

    expect(_paths(app), [loginPath]); // nothing sent to restore
    expect(find.widgetWithText(AppButton, _offer), findsOneWidget);
  });

  testWidgets('confirmed, the same credentials restore the account with no '
      'bearer, and only the fresh tokens are kept', (tester) async {
    final app = await _start(tester);
    app.api.on(
      'POST',
      cancelDeletionPath,
      (_) => json(200, tokenPair('fresh-access', 'fresh-refresh')),
    );
    await _signIn(tester);

    await _restoreConfirmed(tester);

    expect(find.byType(ArticlesScreen), findsOneWidget);
    final cancel = app.api.requests.firstWhere(
      (r) => r.path == cancelDeletionPath,
    );
    expect(cancel.data, {'email': _email, 'password': _secret});
    expect(cancel.headers['Authorization'], isNull);
    expect(app.store.stored?.accessToken, 'fresh-access');
    expect(app.store.writes, 1); // the tokens, once; never the credentials
    expect(
      appRouter(tester).routerDelegate.currentConfiguration.uri.toString(),
      AppRoutes.articles,
    );
  });

  testWidgets('past the window the account stays pending: said plainly, and '
      'the offer goes', (tester) async {
    final app = await _start(tester);
    app.api.on(
      'POST',
      cancelDeletionPath,
      (_) => json(403, envelope('FORBIDDEN_ACCOUNT_DELETION_PENDING')),
    );
    await _signIn(tester);

    await _restoreConfirmed(tester);

    expect(find.text(restoreWindowClosedMessage), findsOneWidget);
    expect(find.widgetWithText(AppButton, _offer), findsNothing);
    expect(find.textContaining('purge'), findsNothing); // nothing claimed
    expect(app.store.stored, isNull);
  });

  for (final (name, status, code, message) in [
    (
      'a rate limit',
      429,
      'RATE_LIMITED',
      "You've made a lot of requests. Please wait a moment and try again.",
    ),
    (
      'wrong credentials',
      401,
      'AUTH_INVALID_CREDENTIALS',
      'The email or password is incorrect.',
    ),
  ]) {
    testWidgets('$name keeps the offer, with the catalog message', (
      tester,
    ) async {
      final app = await _start(tester);
      app.api.on(
        'POST',
        cancelDeletionPath,
        (_) => json(status, envelope(code)),
      );
      await _signIn(tester);

      await _restoreConfirmed(tester);

      expect(find.text(message), findsOneWidget);
      expect(find.widgetWithText(AppButton, _offer), findsOneWidget);
      expect(app.store.stored, isNull);
    });
  }

  testWidgets('an ambiguous offline answer can be retried; finding the account '
      'already restored, the retry signs in', (tester) async {
    final app = await _start(tester);
    var attempts = 0;
    app.api.on(
      'POST',
      cancelDeletionPath,
      (request) => ++attempts == 1
          ? offline(request) // it may have restored the account anyway
          : json(409, envelope('CONFLICT_INVALID_TRANSITION')),
    );
    await _signIn(tester);
    await _restoreConfirmed(tester);
    expect(
      find.text("You're offline. Connect to the internet and try again."),
      findsOneWidget,
    );
    app.api.on(
      'POST',
      loginPath,
      (_) => json(200, tokenPair('signed-in', 'signed-in-refresh')),
    );

    await _restoreConfirmed(tester);

    expect(find.byType(ArticlesScreen), findsOneWidget);
    expect(_paths(app), [
      loginPath,
      cancelDeletionPath,
      cancelDeletionPath,
      loginPath,
      ...app.api.requests.skip(4).map((r) => r.path),
    ]);
    expect(app.store.stored?.accessToken, 'signed-in');
  });

  testWidgets('"Use a different account" clears the offer', (tester) async {
    await _start(tester);
    await _signIn(tester);

    await _tap(
      tester,
      find.widgetWithText(AppButton, 'Use a different account'),
    );

    expect(find.widgetWithText(AppButton, _offer), findsNothing);
    expect(find.byType(SignInScreen), findsOneWidget);
  });

  for (final brightness in Brightness.values) {
    testWidgets(
      '${brightness.name}: the offer meets the contrast, touch-target '
      'and labelling guidelines',
      (tester) async {
        final handle = tester.ensureSemantics();
        await _start(tester, brightness: brightness);
        await _signIn(tester);

        await expectLater(tester, meetsGuideline(androidTapTargetGuideline));
        await expectLater(tester, meetsGuideline(iOSTapTargetGuideline));
        await expectLater(tester, meetsGuideline(labeledTapTargetGuideline));
        await expectLater(tester, meetsGuideline(textContrastGuideline));
        handle.dispose();
      },
    );
  }

  testWidgets('at 200% text on a 320 dp phone the offer fits and stays '
      'reachable (REQ-A11Y-005)', (tester) async {
    await _start(tester, textScale: 2, width: 320);
    await _signIn(tester);

    expect(tester.takeException(), isNull);
    await tester.ensureVisible(find.widgetWithText(AppButton, _offer));
    await tester.pumpAndSettle();
    expect(tester.takeException(), isNull);
  });
}
