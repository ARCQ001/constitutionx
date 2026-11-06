// The registration screen — ADR 0011 (K1, K3, B9); REQ-FE-003, REQ-ERR-003,
// REQ-A11Y-003.
//
// The whole app over a scripted API: field problems stop anything being sent;
// a created account is signed in to with the same credentials and the guard
// moves on; a registered email shows the server's message; and an account
// created but not signed in to offers only "Go to sign in".

import 'package:constitutionx/features/articles/presentation/articles_screen.dart';
import 'package:constitutionx/features/auth/data/account_remote_data_source.dart';
import 'package:constitutionx/features/auth/presentation/register_screen.dart';
import 'package:constitutionx/features/auth/presentation/sign_in_screen.dart';
import 'package:constitutionx/shared/components/app_button.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

import '../support/fake_api_adapter.dart';
import '../support/fake_auth_app.dart';
import '../support/part_iii_api.dart';

Map<String, Object?> get _created => {
  'data': {
    'id': 'fixture-user',
    'email': 'new@example.test',
    'display_name': 'Fixture',
    'timezone_offset_minutes': 0,
    'created_at': '2026-10-11T10:00:00Z',
  },
  'meta': <String, Object?>{},
};

Future<FakeAuthApp> _start(WidgetTester tester) async {
  tester.view
    ..physicalSize = const Size(1080, 3200)
    ..devicePixelRatio = 2;
  addTearDown(tester.view.reset);
  final app = await FakeAuthApp.start(signedIn: false);
  await tester.pumpWidget(app.widget);
  await tester.pumpAndSettle();
  await tester.tap(find.widgetWithText(AppButton, 'Create an account'));
  await tester.pumpAndSettle();
  expect(find.byType(RegisterScreen), findsOneWidget);
  return app;
}

Future<void> _fill(
  WidgetTester tester, {
  String email = 'new@example.test',
  String name = 'Fixture',
  String password = 'fixture-pass-12',
  String? confirmation,
}) async {
  final fields = find.byType(TextField);
  await tester.enterText(fields.at(0), email);
  await tester.enterText(fields.at(1), name);
  await tester.enterText(fields.at(2), password);
  await tester.enterText(fields.at(3), confirmation ?? password);
  await tester.tap(find.widgetWithText(AppButton, 'Create account'));
  await tester.pumpAndSettle();
}

void main() {
  testWidgets('the fields are labelled, in reading order, with the password '
      'rule stated up front', (tester) async {
    await _start(tester);

    for (final label in [
      'Email',
      'Display name (optional)',
      'Password',
      'Confirm password',
    ]) {
      expect(find.text(label), findsOneWidget);
    }
    expect(find.text('At least 12 characters.'), findsOneWidget);
    expect(find.bySemanticsLabel('Show passwords'), findsOneWidget);
  });

  testWidgets('problems show under their fields and nothing is sent', (
    tester,
  ) async {
    final app = await _start(tester);

    await _fill(
      tester,
      email: 'not-an-email',
      password: 'short',
      name: 'a' * 65,
    );

    expect(find.text('Enter a valid email address.'), findsOneWidget);
    expect(find.text('Use at least 12 characters.'), findsOneWidget);
    expect(
      find.text('Display names can be up to 64 characters.'),
      findsOneWidget,
    );
    expect(app.api.requests, isEmpty);

    await _fill(tester, confirmation: 'fixture-pass-13');
    expect(find.text("The passwords don't match."), findsOneWidget);
    expect(app.api.requests, isEmpty);
  });

  testWidgets('a created account is signed in to with the same credentials, '
      'and the guard moves on to Articles', (tester) async {
    final app = await _start(tester);
    scriptPartIII(app.api);
    app.api
      ..on('POST', registerPath, (_) => json(201, _created))
      ..on('POST', '/auth/login', (_) => json(200, tokenPair('a-2', 'r-2')));

    await _fill(tester);

    expect(find.byType(ArticlesScreen), findsOneWidget);
    expect(
      [for (final r in app.api.requests.take(2)) r.path],
      [registerPath, '/auth/login'],
    );
    expect(app.api.requests[0].data, {
      'email': 'new@example.test',
      'password': 'fixture-pass-12',
      'display_name': 'Fixture',
    });
    expect(app.api.requests[1].data, {
      'email': 'new@example.test',
      'password': 'fixture-pass-12',
    });
    expect(app.store.stored?.accessToken, 'a-2');
  });

  testWidgets('a registered email shows the server\'s message and can be '
      'corrected (K3)', (tester) async {
    final app = await _start(tester);
    app.api.on(
      'POST',
      registerPath,
      (_) => json(409, envelope('CONFLICT_EMAIL_ALREADY_REGISTERED')),
    );

    await _fill(tester);

    expect(
      find.text('An account with this email already exists.'),
      findsOneWidget,
    );
    expect(find.widgetWithText(AppButton, 'Create account'), findsOneWidget);
    expect(app.api.count('POST', '/auth/login'), 0);
  });

  testWidgets('created but not signed in: says so, offers only "Go to sign '
      'in", and never registers again', (tester) async {
    final app = await _start(tester);
    app.api
      ..on('POST', registerPath, (_) => json(201, _created))
      ..on('POST', '/auth/login', (_) => json(429, envelope('RATE_LIMITED')));

    await _fill(tester);

    expect(
      find.text('Your account was created. Sign in to continue.'),
      findsOneWidget,
    );
    expect(find.widgetWithText(AppButton, 'Create account'), findsNothing);
    await tester.tap(find.widgetWithText(AppButton, 'Go to sign in'));
    await tester.pumpAndSettle();

    expect(find.byType(SignInScreen), findsOneWidget);
    expect(app.api.count('POST', registerPath), 1);
  });
}
