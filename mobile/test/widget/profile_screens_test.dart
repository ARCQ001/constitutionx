// Profile, editing and account deletion — section 47.1 (REQ-ACC-002), ADR
// 0011 (K1, D6, D7, S8-D3), REQ-CACHE-010, REQ-FE-003, REQ-ERR-003.
//
// The whole app over a scripted API; no real account is ever deleted. The
// profile shows what the server holds; an edit sends only what changed and
// returns to Profile; deletion is two taps from Profile, names what is
// deleted, asks once more, and only then sends the password. A wrong password
// is the field's problem; success shows the purge date and then ends the
// session here, clearing every user's data.

import 'dart:async';

import 'package:constitutionx/features/auth/presentation/sign_in_screen.dart';
import 'package:constitutionx/features/learn/data/learn_remote_data_source.dart';
import 'package:constitutionx/features/profile/presentation/delete_account_screen.dart';
import 'package:constitutionx/features/profile/presentation/edit_profile_screen.dart';
import 'package:constitutionx/features/profile/presentation/profile_screen.dart';
import 'package:constitutionx/shared/components/app_button.dart';
import 'package:dio/dio.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

import '../support/fake_api_adapter.dart';
import '../support/fake_auth_app.dart';
import '../support/learn_api.dart';
import '../support/part_iii_api.dart';

Map<String, Object?> _profile({
  String? name = 'Fixture Reader',
  int tz = 330,
}) => {
  'data': {
    'id': 'fixture-user',
    'email': 'reader@example.test',
    'display_name': name,
    'timezone_offset_minutes': tz,
    'created_at': '2026-10-01T12:00:00Z',
  },
  'meta': <String, Object?>{},
};

Future<FakeAuthApp> _start(WidgetTester tester) async {
  tester.view
    ..physicalSize = const Size(1080, 3200)
    ..devicePixelRatio = 2;
  addTearDown(tester.view.reset);
  final app = await FakeAuthApp.start();
  scriptPartIII(app.api);
  scriptLearn(app.api);
  app.api.on('GET', '/auth/me', (_) => json(200, _profile()));
  await tester.pumpWidget(app.widget);
  await tester.pumpAndSettle();
  await _tap(tester, find.text('Profile').last);
  return app;
}

Future<void> _tap(WidgetTester tester, Finder finder) async {
  await tester.ensureVisible(finder);
  await tester.tap(finder);
  await tester.pumpAndSettle();
}

Finder _button(String label) => find.widgetWithText(AppButton, label);

void main() {
  testWidgets('Profile shows the account as served: name, email, time zone '
      'and the date it was created, never an id', (tester) async {
    await _start(tester);

    expect(find.byType(ProfileScreen), findsOneWidget);
    expect(find.text('Fixture Reader'), findsOneWidget);
    expect(find.text('reader@example.test'), findsOneWidget);
    expect(find.text('UTC+05:30'), findsOneWidget);
    expect(find.text('1 October 2026'), findsOneWidget);
    expect(find.textContaining('fixture-user'), findsNothing);
  });

  testWidgets('a profile that fails to load can be retried', (tester) async {
    tester.view
      ..physicalSize = const Size(1080, 3200)
      ..devicePixelRatio = 2;
    addTearDown(tester.view.reset);
    var online = false; // offline until the user retries
    final app = await FakeAuthApp.start();
    scriptPartIII(app.api);
    app.api.on(
      'GET',
      '/auth/me',
      (request) => online ? json(200, _profile()) : offline(request),
    );
    await tester.pumpWidget(app.widget);
    await tester.pumpAndSettle();
    await _tap(tester, find.text('Profile').last);

    online = true;
    await _tap(tester, _button('Try again'));

    expect(find.text('Fixture Reader'), findsOneWidget);
  });

  testWidgets('editing sends only what changed, then returns to Profile '
      'showing the saved profile', (tester) async {
    final app = await _start(tester);
    app.api.on(
      'PATCH',
      '/auth/me',
      (_) => json(200, _profile(name: null, tz: 0)),
    );

    await _tap(tester, _button('Edit profile'));
    expect(find.byType(EditProfileScreen), findsOneWidget);
    final save = tester.widget<AppButton>(_button('Save'));
    expect(save.onPressed, isNull, reason: 'nothing changed yet');

    await tester.enterText(find.byType(TextField), '   ');
    await tester.pump();
    await _tap(tester, find.text('Time zone'));
    await _tap(tester, find.text('UTC+00:00'));
    await _tap(tester, _button('Save'));

    expect(app.api.requests.last.data, {
      'display_name': null,
      'timezone_offset_minutes': 0,
    });
    expect(find.byType(ProfileScreen), findsOneWidget);
    expect(find.text('No display name'), findsOneWidget);
    expect(find.text('UTC+00:00'), findsOneWidget);
    expect(find.text('Profile saved.'), findsOneWidget);
  });

  testWidgets('a failed save keeps the form and says why', (tester) async {
    final app = await _start(tester);
    app.api.on('PATCH', '/auth/me', offline);

    await _tap(tester, _button('Edit profile'));
    await tester.enterText(find.byType(TextField), 'New Name');
    await tester.pump();
    await _tap(tester, _button('Save'));

    expect(find.byType(EditProfileScreen), findsOneWidget);
    expect(find.text(AppErrorMessages.offline), findsOneWidget);
  });

  testWidgets('deletion is two taps from Profile and names what is deleted '
      'before anything is sent (REQ-ACC-002)', (tester) async {
    final app = await _start(tester);
    final before = app.api.requests.length;

    await _tap(tester, _button('Delete account'));

    expect(find.byType(DeleteAccountScreen), findsOneWidget);
    for (final item in deletedData) {
      expect(find.text('• $item'), findsOneWidget);
    }
    expect(find.textContaining('not personal data'), findsOneWidget);
    // Restoring is offered by sign-in (§47.1), and the screen says how.
    expect(
      find.textContaining('restore your account by signing in again'),
      findsOneWidget,
    );
    expect(app.api.requests.length, before);
  });

  testWidgets('an empty password is refused locally, and cancelling the '
      'confirmation sends nothing', (tester) async {
    final app = await _start(tester);
    await _tap(tester, _button('Delete account'));

    await _tap(tester, _button('Delete my account'));
    expect(find.text('Enter your password to confirm.'), findsWidgets);
    expect(find.text('Delete your account?'), findsNothing);

    await tester.enterText(find.byType(TextField), 'fixture password');
    await _tap(tester, _button('Delete my account'));
    expect(find.text('Delete your account?'), findsOneWidget);
    await _tap(tester, _button('Cancel'));

    expect(app.api.count('DELETE', '/auth/me'), 0);
    expect(app.store.stored, isNotNull);
  });

  testWidgets('a wrong password is the field\'s own problem, and the session '
      'stays', (tester) async {
    final app = await _start(tester);
    app.api.on(
      'DELETE',
      '/auth/me',
      (_) => json(401, envelope('AUTH_INVALID_CREDENTIALS')),
    );
    await _tap(tester, _button('Delete account'));

    await tester.enterText(find.byType(TextField), 'wrong');
    await _tap(tester, _button('Delete my account'));
    await _tap(tester, _button('Delete'));

    expect(find.text('That password is incorrect.'), findsOneWidget);
    expect(find.text('The email or password is incorrect.'), findsNothing);
    expect(find.byType(DeleteAccountScreen), findsOneWidget);
    expect(app.store.stored, isNotNull);
  });

  testWidgets('a confirmed request sends the password once, shows the purge '
      'date, then ends the session here and clears every user\'s data', (
    tester,
  ) async {
    final app = await _start(tester);
    app.api.on(
      'DELETE',
      '/auth/me',
      (_) => json(202, {
        'data': {
          'status': 'deletion_requested',
          'deletion_requested_at': '2026-10-11T10:00:00Z',
          'purge_after': '2026-11-10T10:00:00Z',
        },
        'meta': <String, Object?>{},
      }),
    );
    await _tap(tester, find.text('Learn').last); // Learn's list is loaded
    await _tap(tester, find.text('Profile').last);
    await _tap(tester, _button('Delete account'));

    await tester.enterText(find.byType(TextField), 'fixture password');
    await _tap(tester, _button('Delete my account'));
    await _tap(tester, _button('Delete'));

    expect(app.api.requests.last.data, {'password': 'fixture password'});
    expect(find.text('Deletion requested'), findsOneWidget);
    expect(find.textContaining('10 November 2026'), findsOneWidget);
    expect(
      find.textContaining('you can restore it by signing in again'),
      findsOneWidget,
    );
    await _tap(tester, _button('OK'));

    expect(find.byType(SignInScreen), findsOneWidget);
    expect(app.store.stored, isNull);
    expect(app.api.count('DELETE', '/auth/me'), 1);
    expect(app.api.count('POST', '/auth/logout'), 0); // the server ended it

    await signInAsA2(tester, app.api);
    await _tap(tester, find.text('Learn').last);
    expect(app.api.count('GET', learnModulesPath), 2); // nothing kept
  });

  testWidgets('a receipt dismissed by tapping outside it still signs out, '
      'and the tokens were gone before it closed', (tester) async {
    final app = await _start(tester);
    app.api.on('DELETE', '/auth/me', (_) => json(202, _receiptBody));
    await _tap(tester, _button('Delete account'));
    await tester.enterText(find.byType(TextField), 'fixture password');
    await _tap(tester, _button('Delete my account'));
    await _tap(tester, _button('Delete'));

    expect(find.text('Deletion requested'), findsOneWidget);
    expect(app.store.stored, isNull); // dropped as soon as it succeeded
    await tester.tapAt(const Offset(4, 4)); // outside the dialog
    await tester.pumpAndSettle();

    expect(find.byType(SignInScreen), findsOneWidget);
  });

  testWidgets('the screen cannot be left while the request is in flight', (
    tester,
  ) async {
    final app = await _start(tester);
    final answer = Completer<ResponseBody>();
    app.api.on('DELETE', '/auth/me', (_) => answer.future);
    await _tap(tester, _button('Delete account'));
    await tester.enterText(find.byType(TextField), 'fixture password');
    await _tap(tester, _button('Delete my account'));
    await tester.tap(_button('Delete'));
    await tester.pump();
    await tester.pump(const Duration(milliseconds: 400));

    await tester.binding.handlePopRoute(); // the system Back
    await tester.pump(const Duration(milliseconds: 400));
    expect(find.byType(DeleteAccountScreen), findsOneWidget);

    answer.complete(json(202, _receiptBody));
    await tester.pumpAndSettle();
    expect(find.text('Deletion requested'), findsOneWidget);
    await _tap(tester, _button('OK'));
    expect(find.byType(SignInScreen), findsOneWidget);
  });

  testWidgets('a deletion that fails for another reason keeps the session '
      'and offers to try again', (tester) async {
    final app = await _start(tester);
    app.api.on(
      'DELETE',
      '/auth/me',
      (_) => json(503, envelope('UPSTREAM_UNAVAILABLE')),
    );
    await _tap(tester, _button('Delete account'));

    await tester.enterText(find.byType(TextField), 'fixture password');
    await _tap(tester, _button('Delete my account'));
    await _tap(tester, _button('Delete'));

    expect(
      find.text(
        'The learning service is temporarily unavailable. '
        'Please try again shortly.',
      ),
      findsOneWidget,
    );
    expect(app.store.stored, isNotNull);
    expect(
      tester.widget<AppButton>(_button('Delete my account')).onPressed,
      isNotNull,
    );
  });
}

const Map<String, Object?> _receiptBody = {
  'data': {
    'status': 'deletion_requested',
    'deletion_requested_at': '2026-10-11T10:00:00Z',
    'purge_after': '2026-11-10T10:00:00Z',
  },
  'meta': <String, Object?>{},
};

/// The catalog messages these tests expect, from section 34.
abstract final class AppErrorMessages {
  static const offline =
      "You're offline. Connect to the internet and try again.";
}
