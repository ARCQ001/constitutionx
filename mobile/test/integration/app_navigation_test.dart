// The application shell and its journeys — REQ-FE-009, REQ-UIX-005,
// REQ-CACHE-010; ADR 0013 (P6); ADR 0012 (mobile contract); ADR 0011 (Mobile).
//
// The whole app over scripted APIs. Only working modules are destinations:
// Articles, Learn and Profile. Learn → module → Article opens the existing
// Article detail, and Back returns to the module, then to Learn, each as it
// was left; a deep link builds the same stack. Each tab keeps its own state.
// Signed out, every private route leads to sign-in, and sign-in and
// registration lead to each other. Signing out resets every user's data.

import 'package:constitutionx/core/routing/app_router.dart';
import 'package:constitutionx/features/articles/presentation/article_detail_screen.dart';
import 'package:constitutionx/features/articles/presentation/articles_screen.dart';
import 'package:constitutionx/features/auth/presentation/register_screen.dart';
import 'package:constitutionx/features/auth/presentation/sign_in_screen.dart';
import 'package:constitutionx/features/learn/data/learn_remote_data_source.dart';
import 'package:constitutionx/features/learn/presentation/learn_module_screen.dart';
import 'package:constitutionx/features/learn/presentation/learn_screen.dart';
import 'package:constitutionx/features/profile/presentation/profile_screen.dart';
import 'package:constitutionx/shared/components/app_button.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:go_router/go_router.dart';

import '../support/fake_api_adapter.dart';
import '../support/fake_auth_app.dart';
import '../support/learn_api.dart';
import '../support/part_iii_api.dart';

Map<String, Object?> get _profile => {
  'data': {
    'id': 'fixture-user',
    'email': 'reader@example.test',
    'display_name': 'Fixture Reader',
    'timezone_offset_minutes': 330,
    'created_at': '2026-10-01T12:00:00Z',
  },
  'meta': <String, Object?>{},
};

Future<FakeAuthApp> _start(WidgetTester tester, {bool signedIn = true}) async {
  tester.view
    ..physicalSize = const Size(1080, 3200)
    ..devicePixelRatio = 2;
  addTearDown(tester.view.reset);
  final app = await FakeAuthApp.start(signedIn: signedIn);
  scriptPartIII(app.api);
  scriptLearn(app.api);
  app.api.on('GET', '/auth/me', (_) => json(200, _profile));
  await tester.pumpWidget(app.widget);
  await tester.pumpAndSettle();
  return app;
}

Finder _tab(String label) =>
    find.descendant(of: find.byType(NavigationBar), matching: find.text(label));

/// The location on top of the router's stack: a pushed route's own location
/// when one was pushed, else the configuration's.
String _location(WidgetTester tester) {
  final configuration = appRouter(tester).routerDelegate.currentConfiguration;
  final top = configuration.last;
  return top is ImperativeRouteMatch
      ? top.matches.uri.toString()
      : configuration.uri.toString();
}

/// The selected bottom-navigation destination.
int _selectedTab(WidgetTester tester) =>
    tester.widget<NavigationBar>(find.byType(NavigationBar)).selectedIndex;

Future<void> _tap(WidgetTester tester, Finder finder) async {
  await tester.tap(finder);
  await tester.pumpAndSettle();
}

void main() {
  testWidgets('signed in, the shell offers exactly the working modules: '
      'Home, Articles, Learn, Quizzes and Profile; Articles stays the first '
      'screen', (tester) async {
    await _start(tester);

    final bar = tester.widget<NavigationBar>(find.byType(NavigationBar));
    expect(bar.destinations, hasLength(5));
    for (final label in ['Home', 'Articles', 'Learn', 'Quizzes', 'Profile']) {
      expect(_tab(label), findsOneWidget);
    }
    for (final future in ['AI Teacher', 'Progress', 'Scenario', 'Role Play']) {
      expect(_tab(future), findsNothing, reason: 'no placeholder for $future');
    }
    expect(find.byType(ArticlesScreen), findsOneWidget);
    expect(_selectedTab(tester), 1);
  });

  testWidgets('Learn → module → Article pushes the canonical /articles/:id; '
      'Back returns to the module, then to Learn, with nothing reloaded', (
    tester,
  ) async {
    final app = await _start(tester);

    await _tap(tester, _tab('Learn'));
    expect(_location(tester), AppRoutes.learn);
    await _tap(tester, find.text('[Fixture module 7]'));
    expect(_location(tester), AppRoutes.learnModule(moduleId(7)));
    await _tap(tester, find.text('Article 31A · III'));

    // The one Article route, the same screen the Articles list opens (P6).
    expect(_location(tester), AppRoutes.article(partIIIId('31A')));
    expect(find.byType(ArticleDetailScreen), findsOneWidget);
    expect(app.api.bearers('GET', partIIIPath('31A')), ['Bearer access-1']);

    await tester.pageBack();
    await tester.pumpAndSettle();
    expect(_location(tester), AppRoutes.learnModule(moduleId(7)));
    expect(find.byType(LearnModuleScreen), findsOneWidget);
    expect(_selectedTab(tester), 2); // still in Learn
    await tester.pageBack();
    await tester.pumpAndSettle();
    expect(_location(tester), AppRoutes.learn);
    expect(find.byType(LearnScreen), findsOneWidget);
    expect(app.api.count('GET', learnModulesPath), 1);
    expect(app.api.count('GET', modulePath(7)), 1);
  });

  testWidgets('from the Articles list, an Article is the same route and Back '
      'returns to the list (ADR 0012)', (tester) async {
    await _start(tester);

    await _tap(tester, find.text('Article 12 · III'));
    expect(_location(tester), AppRoutes.article(partIIIId('12')));
    await tester.pageBack();
    await tester.pumpAndSettle();

    expect(_location(tester), AppRoutes.articles);
    expect(find.byType(ArticlesScreen), findsOneWidget);
  });

  testWidgets('a deep link to /articles/:id opens over the Articles list, '
      'whichever tab was open, and Back returns to that list', (tester) async {
    await _start(tester);
    await _tap(tester, _tab('Learn'));

    appRouter(tester).go(AppRoutes.article(partIIIId('31B')));
    await tester.pumpAndSettle();
    expect(find.byType(ArticleDetailScreen), findsOneWidget);
    expect(_location(tester), AppRoutes.article(partIIIId('31B')));

    await tester.pageBack();
    await tester.pumpAndSettle();
    expect(_location(tester), AppRoutes.articles);
    expect(find.byType(ArticlesScreen), findsOneWidget);
    expect(_selectedTab(tester), 1); // Articles
  });

  testWidgets('an Article a module links but the server no longer serves '
      'offers "Back to module", which returns to it', (tester) async {
    final app = await _start(tester);
    app.api.on(
      'GET',
      partIIIPath('31C'),
      (_) => json(404, envelope('ARTICLE_NOT_FOUND')),
    );
    await _tap(tester, _tab('Learn'));
    await _tap(tester, find.text('[Fixture module 7]'));
    await _tap(tester, find.text('Article 31C · III'));

    expect(find.widgetWithText(AppButton, 'Back to Articles'), findsNothing);
    await _tap(tester, find.widgetWithText(AppButton, 'Back to module'));

    expect(_location(tester), AppRoutes.learnModule(moduleId(7)));
    expect(find.byType(LearnModuleScreen), findsOneWidget);
  });

  testWidgets('each tab keeps its own place: returning to Learn shows the '
      'module left open, with no request', (tester) async {
    final app = await _start(tester);

    await _tap(tester, _tab('Learn'));
    await _tap(tester, find.text('Fixture module 2'));
    await _tap(tester, _tab('Articles'));
    expect(find.byType(ArticlesScreen), findsOneWidget);
    await _tap(tester, _tab('Learn'));

    expect(find.byType(LearnModuleScreen), findsOneWidget);
    expect(app.api.count('GET', modulePath(2)), 1);

    // Tapping the current tab again returns to its first screen.
    await _tap(tester, _tab('Learn'));
    expect(find.byType(LearnScreen), findsOneWidget);
  });

  testWidgets('signed out, private routes lead to sign-in and fetch nothing; '
      'sign-in and registration lead to each other', (tester) async {
    final app = await _start(tester, signedIn: false);

    for (final location in [
      AppRoutes.learn,
      AppRoutes.learnModule(moduleId(1)),
      AppRoutes.profile,
      AppRoutes.deleteAccount,
    ]) {
      appRouter(tester).go(location);
      await tester.pumpAndSettle();
      expect(find.byType(SignInScreen), findsOneWidget, reason: location);
    }
    expect(app.api.requests, isEmpty);
    expect(find.byType(NavigationBar), findsNothing);

    await _tap(tester, find.widgetWithText(AppButton, 'Create an account'));
    expect(find.byType(RegisterScreen), findsOneWidget);
    await _tap(
      tester,
      find.widgetWithText(AppButton, 'I already have an account'),
    );
    expect(find.byType(SignInScreen), findsOneWidget);
  });

  testWidgets('signing out from Profile clears the session and every user\'s '
      'data: signing in again loads Learn and Profile afresh', (tester) async {
    final app = await _start(tester);
    await _tap(tester, _tab('Learn'));
    await _tap(tester, _tab('Profile'));
    expect(find.text('Fixture Reader'), findsOneWidget);
    app.api.on('POST', '/auth/logout', (_) => json(204, null));

    await tester.scrollUntilVisible(
      find.widgetWithText(AppButton, 'Sign out'),
      200,
    );
    await _tap(tester, find.widgetWithText(AppButton, 'Sign out'));
    await _tap(tester, find.widgetWithText(AppButton, 'Sign out').last);

    expect(find.byType(SignInScreen), findsOneWidget);
    expect(app.store.stored, isNull);
    expect(app.api.count('POST', '/auth/logout'), 1);

    await signInAsA2(tester, app.api);
    await _tap(tester, _tab('Learn'));
    await _tap(tester, _tab('Profile'));

    expect(app.api.count('GET', learnModulesPath), 2);
    expect(app.api.count('GET', '/auth/me'), 2);
    expect(find.byType(ProfileScreen), findsOneWidget);
  });
}
