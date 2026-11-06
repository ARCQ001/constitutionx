// Session safety around account changes — ADR 0011 (D7, S9-D10), REQ-CACHE-010,
// REQ-FE-007, REQ-FE-010; section 47.1.
//
// Without widgets, over the whole app's providers and a scripted API: a
// deletion that succeeds drops this device's tokens at once and signs out even
// when nobody is left to show the receipt; a failure keeps the session; a late
// answer never fills a signed-out user's profile; and an account created but
// not signed in to is never registered twice. No real account is touched.

import 'dart:async';

import 'package:constitutionx/core/security/token_store.dart';
import 'package:constitutionx/features/auth/application/auth_controller.dart';
import 'package:constitutionx/features/auth/application/auth_state.dart';
import 'package:constitutionx/features/auth/application/register_controller.dart';
import 'package:constitutionx/features/auth/data/account_remote_data_source.dart';
import 'package:constitutionx/features/profile/application/delete_account_controller.dart';
import 'package:constitutionx/features/profile/application/edit_profile_controller.dart';
import 'package:constitutionx/features/profile/application/profile_controller.dart';
import 'package:constitutionx/shared/models/view_state.dart';
import 'package:dio/dio.dart';
import 'package:flutter_test/flutter_test.dart';

import '../../../support/fake_api_adapter.dart';
import '../../../support/fake_auth_app.dart';

Map<String, Object?> _profile(String name) => {
  'data': {
    'id': 'fixture-user',
    'email': 'reader@example.test',
    'display_name': name,
    'timezone_offset_minutes': 0,
    'created_at': '2026-10-01T12:00:00Z',
  },
  'meta': <String, Object?>{},
};

const Map<String, Object?> _receipt = {
  'data': {
    'status': 'deletion_requested',
    'deletion_requested_at': '2026-10-11T10:00:00Z',
    'purge_after': '2026-11-10T10:00:00Z',
  },
  'meta': <String, Object?>{},
};

void main() {
  group('deletion', () {
    test(
      'success drops the tokens at once, before any receipt is shown',
      () async {
        final app = await FakeAuthApp.start();
        app.api.on('DELETE', mePath, (_) => json(202, _receipt));
        final container = app.container();
        final sub = container.listen(
          deleteAccountControllerProvider,
          (_, _) {},
        );
        addTearDown(sub.close);

        await container
            .read(deleteAccountControllerProvider.notifier)
            .submit('fixture password');

        expect(
          container.read(deleteAccountControllerProvider).request,
          isA<ViewSuccess<Object?>>(),
        );
        expect(container.read(activeSessionProvider).tokens, isNull);
        expect(app.store.stored, isNull);
      },
    );

    test('a controller disposed while the request is in flight still signs '
        'out fully when it succeeds', () async {
      final app = await FakeAuthApp.start();
      final answer = Completer<ResponseBody>();
      app.api.on('DELETE', mePath, (_) => answer.future);
      final container = app.container();
      final sub = container.listen(deleteAccountControllerProvider, (_, _) {});
      final arrived = app.api.arrival('DELETE', mePath);

      final request = container
          .read(deleteAccountControllerProvider.notifier)
          .submit('fixture password');
      await arrived;
      sub.close(); // the screen went away
      await Future<void>.delayed(Duration.zero);
      answer.complete(json(202, _receipt));
      await request;

      expect(container.read(activeSessionProvider).tokens, isNull);
      expect(app.store.stored, isNull);
      expect(
        container.read(authControllerProvider),
        const AuthState.signedOut(),
      );
    });

    for (final (name, status, code) in [
      ('a wrong password', 401, 'AUTH_INVALID_CREDENTIALS'),
      ('an unavailable service', 503, 'UPSTREAM_UNAVAILABLE'),
      ('a rate limit', 429, 'RATE_LIMITED'),
    ]) {
      test('$name keeps the session exactly as it was', () async {
        final app = await FakeAuthApp.start();
        app.api.on('DELETE', mePath, (_) => json(status, envelope(code)));
        final container = app.container();
        final sub = container.listen(
          deleteAccountControllerProvider,
          (_, _) {},
        );
        addTearDown(sub.close);

        await container
            .read(deleteAccountControllerProvider.notifier)
            .submit('fixture password');

        expect(
          container.read(activeSessionProvider).tokens?.accessToken,
          'access-1',
        );
        expect(app.store.stored?.accessToken, 'access-1');
        expect(
          container.read(authControllerProvider),
          const AuthState.signedIn(),
        );
      });
    }
  });

  group('late answers', () {
    test('a profile that arrives after sign-out is never shown', () async {
      final app = await FakeAuthApp.start();
      final answer = Completer<ResponseBody>();
      app.api.on('GET', mePath, (_) => answer.future);
      final container = app.container();
      final sub = container.listen(profileControllerProvider, (_, _) {});
      addTearDown(sub.close);
      final arrived = app.api.arrival('GET', mePath);

      final load = container.read(profileControllerProvider.notifier).load();
      await arrived;
      await container.read(authControllerProvider.notifier).endSession();
      answer.complete(json(200, _profile('Previous User')));
      await load;

      expect(
        container.read(profileControllerProvider),
        isA<ViewInitial<Object?>>(),
      );
    });

    test('a profile save that answers after sign-out does not refill the next '
        'user\'s profile', () async {
      final app = await FakeAuthApp.start();
      app.api.on('GET', mePath, (_) => json(200, _profile('First User')));
      final saved = Completer<ResponseBody>();
      app.api.on('PATCH', mePath, (_) => saved.future);
      final container = app.container();
      final profileSub = container.listen(profileControllerProvider, (_, _) {});
      addTearDown(profileSub.close);
      await container.read(profileControllerProvider.notifier).load();
      final original =
          (container.read(profileControllerProvider) as ViewSuccess).data;
      final editSub = container.listen(
        editProfileControllerProvider,
        (_, _) {},
      );
      final arrived = app.api.arrival('PATCH', mePath);

      final save = container
          .read(editProfileControllerProvider.notifier)
          .save(original, displayName: 'Renamed', timezoneOffsetMinutes: 0);
      await arrived;
      await container.read(authControllerProvider.notifier).endSession();
      editSub.close(); // the edit screen goes with the session
      await Future<void>.delayed(Duration.zero);
      saved.complete(json(200, _profile('Renamed')));
      await save;

      expect(
        container.read(profileControllerProvider),
        isA<ViewInitial<Object?>>(),
      );
    });
  });

  group('registration', () {
    test('an account created but not signed in to is never registered again, '
        'and nothing is stored', () async {
      final app = await FakeAuthApp.start(signedIn: false);
      app.api
        ..on('POST', registerPath, (_) => json(201, _profile('New')))
        ..on('POST', '/auth/login', (_) => json(429, envelope('RATE_LIMITED')));
      final container = app.container();
      final sub = container.listen(registerControllerProvider, (_, _) {});
      addTearDown(sub.close);
      final notifier = container.read(registerControllerProvider.notifier);

      Future<void> submit() => notifier.submit(
        email: 'reader@example.test',
        password: 'fixture-pass-12',
        confirmation: 'fixture-pass-12',
      );
      await submit();
      await submit();

      final form = container.read(registerControllerProvider);
      expect(form.accountCreated, isTrue);
      expect(app.api.count('POST', registerPath), 1);
      expect(app.api.count('POST', '/auth/login'), 1);
      expect(app.store.writes, 0);
      expect(form.toString(), isNot(contains('fixture-pass-12')));
    });
  });
}
