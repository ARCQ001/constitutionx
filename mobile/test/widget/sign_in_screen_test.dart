// The sign-in screen's behaviour — REQ-FE-003, REQ-FE-004, REQ-FE-010,
// REQ-ERR-003; ADR 0011 (Mobile, K2); Stage 10 decisions S10-D6, S10-D9 and
// S10-D10. Its accessibility is in sign_in_screen_accessibility_test.dart.
//
// The whole app runs signed out over fakes, so the screen is the one the
// guard shows, and a successful sign-in really moves on to Articles.

import 'dart:async';

import 'package:constitutionx/core/errors/app_error.dart';
import 'package:constitutionx/core/security/token_store.dart';
import 'package:constitutionx/features/articles/data/articles_remote_data_source.dart';
import 'package:constitutionx/features/articles/presentation/articles_screen.dart';
import 'package:constitutionx/features/auth/application/auth_controller.dart';
import 'package:constitutionx/features/auth/application/auth_use_cases.dart';
import 'package:constitutionx/features/auth/domain/credentials.dart';
import 'package:constitutionx/features/auth/presentation/sign_in_screen.dart';
import 'package:constitutionx/shared/components/app_button.dart';
import 'package:dio/dio.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

import '../support/fake_api_adapter.dart';
import '../support/fake_auth_app.dart';

final _email = find.byType(TextField).at(0);
final _password = find.byType(TextField).at(1);
final _signIn = find.widgetWithText(AppButton, 'Sign in');
final _differentAccount = find.widgetWithText(
  AppButton,
  'Use a different account',
);

Future<FakeAuthApp> _signedOut(
  WidgetTester tester, {
  FakeRoute? login,
  bool discard = false,
}) async {
  final app = await FakeAuthApp.start(
    signedIn: false,
    overrides: [
      if (discard) signInProvider.overrideWithValue(_DiscardingSignIn()),
    ],
  );
  if (login != null) app.api.on('POST', '/auth/login', login);
  await tester.pumpWidget(app.widget);
  await tester.pumpAndSettle();
  return app;
}

Future<void> _type(
  WidgetTester tester, {
  String email = 'a@example.test',
  String password = 'pw',
}) async {
  await tester.enterText(_email, email);
  await tester.enterText(_password, password);
}

String _text(WidgetTester tester, Finder field) =>
    tester.widget<TextField>(field).controller!.text;

class _DiscardingSignIn implements SignIn {
  @override
  Future<TokenUpdate> call(Credentials c, {CancelToken? cancelToken}) async =>
      TokenUpdate.discarded;
}

void main() {
  testWidgets('a signed-out user sees the form (S10-D9)', (tester) async {
    await _signedOut(tester);

    expect(find.byType(SignInScreen), findsOneWidget);
    expect(find.text('Sign in'), findsNWidgets(2)); // the title and the button
    expect(find.text('Email'), findsOneWidget);
    expect(find.text('Password'), findsOneWidget);
    expect(_differentAccount, findsNothing);
  });

  testWidgets('what was typed is checked before anything is sent (S10-D9)', (
    tester,
  ) async {
    final app = await _signedOut(tester);

    await tester.tap(_signIn);
    await tester.pump();
    expect(find.text('Enter your email address.'), findsOneWidget);
    expect(find.text('Enter your password.'), findsOneWidget);

    await _type(tester, email: 'example.test', password: 'a' * 129);
    await tester.tap(_signIn);
    await tester.pump();
    expect(find.text('Enter a valid email address.'), findsOneWidget);
    expect(find.text('Passwords can be up to 128 characters.'), findsOneWidget);
    expect(app.api.requests, isEmpty);
  });

  testWidgets('a successful sign-in is stored, and the guard moves on to '
      'Articles', (tester) async {
    final app = await _signedOut(
      tester,
      login: (_) => json(200, tokenPair('access-2', 'refresh-2')),
    );

    await _type(tester, email: ' a@example.test ', password: ' pw ');
    await tester.tap(_signIn);
    await tester.pumpAndSettle();

    final [login, load] = app.api.requests;
    expect(login.data, {'email': 'a@example.test', 'password': ' pw '});
    expect(load.path, articlesPath);
    expect(load.headers['Authorization'], 'Bearer access-2');
    expect(find.byType(ArticlesScreen), findsOneWidget);
    expect(app.store.stored?.accessToken, 'access-2');
  });

  testWidgets('while signing in, the button is loading and nothing more is '
      'sent', (tester) async {
    final answer = Completer<ResponseBody>();
    final app = await _signedOut(tester, login: (_) => answer.future);
    final handle = tester.ensureSemantics();

    await _type(tester);
    await tester.tap(_signIn);
    await tester.pump(Duration.zero); // Dio's zero-delay steps: no time passes
    expect(tester.widget<AppButton>(_signIn).isLoading, isTrue);
    expect(find.bySemanticsLabel('Sign in, loading'), findsOneWidget);
    await tester.tap(_signIn);
    await tester.showKeyboard(_password);
    await tester.testTextInput.receiveAction(TextInputAction.done);
    await tester.pump(Duration.zero);
    expect(app.api.count('POST', '/auth/login'), 1);

    answer.complete(json(200, tokenPair('access-2', 'refresh-2')));
    await tester.pumpAndSettle();
    expect(find.byType(ArticlesScreen), findsOneWidget);
    handle.dispose();
  });

  testWidgets('a failure retrying can fix is shown, and the form stays ready '
      'to send again', (tester) async {
    final app = await _signedOut(
      tester,
      login: (_) => json(401, envelope('AUTH_INVALID_CREDENTIALS')),
    );

    await _type(tester);
    await tester.tap(_signIn);
    await tester.pumpAndSettle();
    expect(find.text('The email or password is incorrect.'), findsOneWidget);
    expect(_differentAccount, findsNothing);
    expect(
      (_text(tester, _email), _text(tester, _password)),
      ('a@example.test', 'pw'),
    );

    await tester.tap(_signIn);
    await tester.pumpAndSettle();
    expect(app.api.count('POST', '/auth/login'), 2);
  });

  testWidgets('one retrying cannot fix offers "Use a different account", '
      'which clears the form and returns to email (S10-D10)', (tester) async {
    await _signedOut(
      tester,
      login: (_) => json(403, envelope('FORBIDDEN_ACCOUNT_DISABLED')),
    );

    await _type(tester);
    await tester.tap(_signIn);
    await tester.pumpAndSettle();
    expect(find.text('This account has been disabled.'), findsOneWidget);

    await tester.tap(_differentAccount);
    await tester.pumpAndSettle();
    expect((_text(tester, _email), _text(tester, _password)), ('', ''));
    expect(find.text('This account has been disabled.'), findsNothing);
    expect(_differentAccount, findsNothing);
    final email = tester.widget<EditableText>(find.byType(EditableText).first);
    expect(email.focusNode.hasFocus, isTrue);
  });

  for (final (name, route, code) in <(String, FakeRoute, AppErrorCode)>[
    ('offline (S10-D6)', offline, AppErrorCode.offline),
    (
      'deletion pending',
      (_) => json(403, envelope('FORBIDDEN_ACCOUNT_DELETION_PENDING')),
      AppErrorCode.accountDeletionPending,
    ),
    (
      'rate limited',
      (_) => json(429, envelope('RATE_LIMITED')),
      AppErrorCode.rateLimited,
    ),
  ]) {
    testWidgets('$name shows the catalog message, word for word', (
      tester,
    ) async {
      await _signedOut(tester, login: route);

      await _type(tester);
      await tester.tap(_signIn);
      await tester.pumpAndSettle();

      expect(find.text(code.message), findsOneWidget);
      expect(_differentAccount, code.isRetryable ? findsNothing : findsOne);
    });
  }

  testWidgets('a sign-in discarded by a session change shows the internal '
      'error and stays here (S10-D10)', (tester) async {
    await _signedOut(tester, discard: true);

    await _type(tester);
    await tester.tap(_signIn);
    await tester.pumpAndSettle();

    expect(find.text(AppErrorCode.internal.message), findsOneWidget);
    expect(find.byType(SignInScreen), findsOneWidget);
  });

  testWidgets('"next" on the email moves to the password, and "done" there '
      'signs in', (tester) async {
    final app = await _signedOut(
      tester,
      login: (_) => json(200, tokenPair('access-2', 'refresh-2')),
    );

    await tester.showKeyboard(_email);
    tester.testTextInput.enterText('a@example.test');
    await tester.testTextInput.receiveAction(TextInputAction.next);
    await tester.pump();
    final password = tester.widget<EditableText>(
      find.byType(EditableText).at(1),
    );
    expect(password.focusNode.hasFocus, isTrue);

    tester.testTextInput.enterText('pw');
    await tester.testTextInput.receiveAction(TextInputAction.done);
    await tester.pumpAndSettle();
    expect(app.api.count('POST', '/auth/login'), 1);
    expect(find.byType(ArticlesScreen), findsOneWidget);
  });

  testWidgets('leaving the screen cancels the sign-in in flight '
      '(REQ-FE-010)', (tester) async {
    final app = await _signedOut(
      tester,
      login: (_) => Completer<ResponseBody>().future,
    );

    await _type(tester);
    await tester.tap(_signIn);
    await tester.pump(Duration.zero); // Dio's zero-delay steps: no time passes
    final request = app.api.requests.single;
    expect(request.cancelToken?.isCancelled, isFalse);

    await tester.pumpWidget(const SizedBox());
    await tester.pump();

    expect(request.cancelToken?.isCancelled, isTrue);
    expect(tester.takeException(), isNull);
    expect(app.store.stored, isNull);
  });

  testWidgets('no error code reaches the screen, only its message '
      '(REQ-UIX-010; REQ-ERR-002)', (tester) async {
    await _signedOut(
      tester,
      login: (_) => json(401, envelope('AUTH_INVALID_CREDENTIALS')),
    );
    await _type(tester);
    await tester.tap(_signIn);
    await tester.pumpAndSettle();

    final shown = tester
        .widgetList<Text>(find.byType(Text))
        .map((t) => t.data ?? '')
        .join(' | ');
    expect(shown, isNot(contains('AUTH_')));
    expect(shown, isNot(contains('AppError')));
  });
}
