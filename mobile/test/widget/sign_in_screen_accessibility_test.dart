// The sign-in screen's accessibility — section 29; REQ-A11Y-003, REQ-A11Y-005,
// REQ-A11Y-006, REQ-UIX-013; ADR 0011 (Mobile, F12); Stage 10 decision S10-D7.
//
// Split from sign_in_screen_test.dart, which these tests would take past the
// 400-line limit (REQ-ARCH-003; S10-D12). This is the commit's accessibility
// gate at widget level; device evidence follows in the evidence commit, and
// no TalkBack result is claimed here (ADR 0009).

import 'package:constitutionx/core/theme/app_spacing.dart';
import 'package:constitutionx/shared/components/app_button.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

import '../support/fake_api_adapter.dart';
import '../support/fake_auth_app.dart';

final _email = find.byType(TextField).at(0);
final _password = find.byType(TextField).at(1);
final _toggle = find.byType(AppIconButton);
final _signIn = find.widgetWithText(AppButton, 'Sign in');
final _differentAccount = find.widgetWithText(
  AppButton,
  'Use a different account',
);

/// Signed out, with every sign-in refused as a disabled account, so the
/// failure and both buttons can be shown.
Future<void> _signedOut(WidgetTester tester) async {
  final app = await FakeAuthApp.start(signedIn: false);
  app.api.on(
    'POST',
    '/auth/login',
    (_) => json(403, envelope('FORBIDDEN_ACCOUNT_DISABLED')),
  );
  await tester.pumpWidget(app.widget);
  await tester.pumpAndSettle();
}

Future<void> _failSignIn(WidgetTester tester) async {
  await tester.enterText(_email, 'a@example.test');
  await tester.enterText(_password, 'pw');
  await tester.ensureVisible(_signIn);
  await tester.tap(_signIn);
  await tester.pumpAndSettle();
}

/// Whether the primary focus is [finder]'s widget or inside it.
bool _focused(WidgetTester tester, Finder finder) {
  final focused = FocusManager.instance.primaryFocus?.context;
  final target = tester.element(finder);
  var inside = focused == target;
  focused?.visitAncestorElements((element) {
    inside = inside || element == target;
    return !inside;
  });
  return inside;
}

void main() {
  testWidgets('the toggle shows and hides the password, says which it will '
      'do, and is exactly the 48 dp target', (tester) async {
    final handle = tester.ensureSemantics();
    await _signedOut(tester);
    bool obscured() => tester.widget<TextField>(_password).obscureText;

    expect(obscured(), isTrue);
    expect(find.bySemanticsLabel('Show password'), findsOneWidget);
    expect(
      tester.getSize(
        find.descendant(of: _toggle, matching: find.byType(InkWell)),
      ),
      const Size.square(AppTouchTarget.minimum),
    );

    await tester.tap(_toggle);
    await tester.pump();
    expect(obscured(), isFalse);
    expect(find.bySemanticsLabel('Hide password'), findsOneWidget);

    await tester.tap(_toggle);
    await tester.pump();
    expect(obscured(), isTrue);
    handle.dispose();
  });

  testWidgets('every control keeps the 48 dp target (REQ-A11Y-003)', (
    tester,
  ) async {
    await _signedOut(tester);
    await _failSignIn(tester);

    for (final control in [_toggle, _signIn, _differentAccount]) {
      final size = tester.getSize(control);
      expect(size.height, greaterThanOrEqualTo(AppTouchTarget.minimum));
      expect(size.width, greaterThanOrEqualTo(AppTouchTarget.minimum));
    }
  });

  testWidgets('focus follows the reading order: email, password, the toggle, '
      'then "Sign in"', (tester) async {
    await _signedOut(tester);
    await tester.tap(_email);
    await tester.pump();

    final order = [_email, _password, _toggle, _signIn];
    for (final (step, control) in order.indexed) {
      if (step > 0) {
        FocusManager.instance.primaryFocus!.nextFocus();
        await tester.pump();
      }
      expect(_focused(tester, control), isTrue, reason: 'step $step');
    }
  });

  testWidgets('the fields tell autofill what they hold, and neither feeds '
      'keyboard learning (S10-D7)', (tester) async {
    await _signedOut(tester);
    final email = tester.widget<TextField>(_email);
    final password = tester.widget<TextField>(_password);

    expect(find.byType(AutofillGroup), findsOneWidget);
    expect(email.autofillHints, [AutofillHints.email]);
    expect(email.keyboardType, TextInputType.emailAddress);
    expect(password.autofillHints, [AutofillHints.password]);
    for (final field in [email, password]) {
      expect((field.autocorrect, field.enableSuggestions), (false, false));
    }
  });

  testWidgets('a failure is announced, as a live region, and marked by an '
      'icon as well as colour (REQ-A11Y-006)', (tester) async {
    final handle = tester.ensureSemantics();
    await _signedOut(tester);
    await _failSignIn(tester);

    const message = 'This account has been disabled.';
    expect(
      tester.getSemantics(find.text(message)),
      isSemantics(label: message, isLiveRegion: true),
    );
    expect(find.byIcon(Icons.error_outline), findsOneWidget);
    handle.dispose();
  });

  for (final brightness in Brightness.values) {
    testWidgets('${brightness.name} theme at 200% text: nothing overflows '
        '(REQ-A11Y-005; REQ-UIX-013)', (tester) async {
      tester.platformDispatcher
        ..textScaleFactorTestValue = 2.0
        ..platformBrightnessTestValue = brightness;
      addTearDown(tester.platformDispatcher.clearAllTestValues);
      await _signedOut(tester);
      await _failSignIn(tester);

      expect(tester.takeException(), isNull);
      expect(
        Theme.of(tester.element(find.byType(Scaffold))).brightness,
        brightness,
      );
      await tester.ensureVisible(_differentAccount);
      expect(find.text('This account has been disabled.'), findsOneWidget);
    });
  }
}
