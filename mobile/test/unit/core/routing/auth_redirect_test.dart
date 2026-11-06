// The single redirect guard — REQ-FE-009; ADR 0011 (Mobile); Stage 10
// decision S10-D2.
//
// The guard is a pure function, so every state × route pair is checked here,
// together with stability: the place a redirect sends you never redirects
// again, so the router cannot loop.

import 'package:constitutionx/core/routing/app_router.dart';
import 'package:constitutionx/features/auth/application/auth_state.dart';
import 'package:flutter_test/flutter_test.dart';

const _signedOut = AuthState.signedOut();
const _signedIn = AuthState.signedIn();

/// Routes the app declares, and one it does not.
const _locations = [
  AppRoutes.articles,
  AppRoutes.signIn,
  AppRoutes.register,
  AppRoutes.gallery,
  AppRoutes.learn,
  AppRoutes.profile,
  AppRoutes.deleteAccount,
  '/articles/fixture-1',
  '/learn/module-7/articles/fixture-31A',
  '/unknown',
];

void main() {
  group('the full state × route matrix', () {
    final debug = {
      (_signedOut, AppRoutes.articles): AppRoutes.signIn,
      (_signedOut, AppRoutes.signIn): null,
      (_signedOut, AppRoutes.register): null, // registration is public
      (_signedOut, AppRoutes.learn): AppRoutes.signIn,
      (_signedOut, AppRoutes.profile): AppRoutes.signIn,
      (_signedOut, AppRoutes.deleteAccount): AppRoutes.signIn,
      (_signedOut, '/learn/module-7/articles/fixture-31A'): AppRoutes.signIn,
      (_signedOut, AppRoutes.gallery): null, // public in debug builds
      (_signedOut, '/articles/fixture-1'): AppRoutes.signIn, // deep link
      (_signedOut, '/unknown'): AppRoutes.signIn,
      (_signedIn, AppRoutes.articles): null,
      (_signedIn, AppRoutes.signIn): AppRoutes.articles,
      (_signedIn, AppRoutes.register): AppRoutes.articles,
      (_signedIn, AppRoutes.learn): null,
      (_signedIn, AppRoutes.profile): null,
      (_signedIn, AppRoutes.deleteAccount): null,
      (_signedIn, '/learn/module-7/articles/fixture-31A'): null,
      (_signedIn, AppRoutes.gallery): null,
      (_signedIn, '/articles/fixture-1'): null,
      (_signedIn, '/unknown'): null,
    };
    for (final MapEntry(key: (auth, location), value: target)
        in debug.entries) {
      test('debug: $auth at $location → ${target ?? 'stay'}', () {
        expect(authRedirect(auth, location, debug: true), target);
      });
    }

    test('release: the gallery is not public, so signed out it leads to '
        'sign-in', () {
      expect(
        authRedirect(_signedOut, AppRoutes.gallery, debug: false),
        AppRoutes.signIn,
      );
      expect(authRedirect(_signedIn, AppRoutes.gallery, debug: false), isNull);
      expect(authRedirect(_signedOut, AppRoutes.signIn, debug: false), isNull);
      expect(
        authRedirect(_signedOut, AppRoutes.register, debug: false),
        isNull,
      );
    });
  });

  test('a redirect is stable: where it leads never redirects again', () {
    for (final debug in [true, false]) {
      for (final auth in [_signedOut, _signedIn]) {
        for (final location in _locations) {
          final target = authRedirect(auth, location, debug: debug);
          if (target == null) continue;
          expect(
            authRedirect(auth, target, debug: debug),
            isNull,
            reason: '$auth $location → $target',
          );
        }
      }
    }
  });

  test('the destination is fixed: nothing in the location chooses it, so '
      'there is no open redirect', () {
    for (final location in [
      '/?from=https://evil.example',
      '/sign-in/../https:',
      'https://evil.example/',
    ]) {
      expect(authRedirect(_signedOut, location), AppRoutes.signIn);
    }
    expect(authRedirect(_signedIn, AppRoutes.signIn), AppRoutes.articles);
  });

  test("an Article's location is under Articles, its id one path segment", () {
    expect(AppRoutes.article('fixture-1'), '/articles/fixture-1');
    expect(AppRoutes.article('a/b?c'), '/articles/a%2Fb%3Fc');
  });

  test('the debug default follows the build: tests run in debug', () {
    expect(authRedirect(_signedOut, AppRoutes.gallery), isNull);
  });
}
