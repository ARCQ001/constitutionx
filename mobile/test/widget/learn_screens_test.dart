// The Learn screens — REQ-FE-003, REQ-FE-004, REQ-UIX-002, REQ-UIX-009,
// REQ-ERR-003, REQ-PERF-003; ADR 0013 (Mobile, A2, A5, P3, P6).
//
// The whole app over the scripted Learn and Part III APIs: every state of the
// list and of a module, paging with an inline retry that never repeats a row,
// a null objective and body that leave no trace, authored text that is shown
// as served, and the session-expired path back to sign-in.

import 'package:constitutionx/core/routing/app_router.dart';
import 'package:constitutionx/features/learn/data/learn_remote_data_source.dart';
import 'package:constitutionx/features/learn/presentation/learn_module_screen.dart';
import 'package:constitutionx/features/learn/presentation/learn_screen.dart';
import 'package:constitutionx/features/auth/presentation/sign_in_screen.dart';
import 'package:constitutionx/shared/components/app_button.dart';
import 'package:constitutionx/shared/components/app_empty_state.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

import '../support/fake_api_adapter.dart';
import '../support/fake_auth_app.dart';
import '../support/learn_api.dart';
import '../support/part_iii_api.dart';

Future<FakeAuthApp> _start(
  WidgetTester tester, {
  void Function(FakeApiAdapter api)? script,
  String location = AppRoutes.learn,
}) async {
  // A tall phone (540 × 1600 dp), so all eight modules are built at once.
  tester.view
    ..physicalSize = const Size(1080, 3200)
    ..devicePixelRatio = 2;
  addTearDown(tester.view.reset);
  final app = await FakeAuthApp.start();
  scriptPartIII(app.api);
  scriptLearn(app.api);
  script?.call(app.api);
  await tester.pumpWidget(app.widget);
  await tester.pumpAndSettle();
  appRouter(tester).go(location);
  await tester.pumpAndSettle();
  return app;
}

Finder _rows() => find.byType(LearnModuleListItem);

List<String> _titles(WidgetTester tester) => [
  for (final row in tester.widgetList<LearnModuleListItem>(_rows()))
    row.module.title,
];

void main() {
  testWidgets('the list shows each module with its position, title as served '
      '(brackets kept), topic and Article count', (tester) async {
    await _start(tester);

    expect(_rows(), findsNWidgets(8));
    expect(find.text('[Fixture module 7]'), findsOneWidget);
    expect(find.text('Module 7 · Fixture topic · 3 Articles'), findsOneWidget);
    expect(
      LearnModuleListItem.semanticLabelFor(
        tester.widget<LearnModuleListItem>(_rows().at(6)).module,
      ),
      'Module 7, [Fixture module 7], Fixture topic, 3 Articles, '
      'Verified source',
    );
    expect(find.textContaining('module-'), findsNothing); // no id shown
  });

  testWidgets('no served module is the empty state, and "Check again" asks '
      'again', (tester) async {
    final app = await _start(
      tester,
      script: (api) =>
          api.on('GET', learnModulesPath, (_) => json(200, noModulesPage)),
    );

    expect(find.byType(AppEmptyState), findsOneWidget);
    expect(find.text('No modules yet'), findsOneWidget);
    await tester.tap(find.widgetWithText(AppButton, 'Check again'));
    await tester.pumpAndSettle();

    expect(app.api.count('GET', learnModulesPath), 2);
  });

  testWidgets('a retryable failure offers "Try again", which loads the list', (
    tester,
  ) async {
    var calls = 0;
    await _start(
      tester,
      script: (api) => api.on(
        'GET',
        learnModulesPath,
        (_) => ++calls == 1
            ? json(503, envelope('UPSTREAM_UNAVAILABLE'))
            : json(200, modulesPage([1, 2])),
      ),
    );

    expect(find.widgetWithText(AppButton, 'Try again'), findsOneWidget);
    await tester.tap(find.widgetWithText(AppButton, 'Try again'));
    await tester.pumpAndSettle();

    expect(_titles(tester), ['Fixture module 1', 'Fixture module 2']);
  });

  testWidgets('a session the server will not refresh ends: the stored session '
      'is cleared and sign-in shows (ADR 0011, D17)', (tester) async {
    final app = await _start(
      tester,
      script: (api) {
        api.on(
          'GET',
          learnModulesPath,
          (_) => json(401, envelope('AUTH_SESSION_EXPIRED')),
        );
        api.on(
          'POST',
          '/auth/refresh',
          (_) => json(401, envelope('AUTH_SESSION_EXPIRED')),
        );
      },
    );

    // A refused refresh signs the user out at once (ADR 0011, D17).
    expect(find.byType(SignInScreen), findsOneWidget);
    expect(app.store.stored, isNull);
  });

  testWidgets('a failed next page keeps the loaded rows, and its retry adds '
      'the next page once, with no duplicate', (tester) async {
    var online = false; // offline until the user retries
    final app = await _start(
      tester,
      script: (api) => api.on('GET', learnModulesPath, (request) {
        if (request.queryParameters['page'] == 1) {
          return json(
            200,
            modulesPage([1, 2, 3, 4, 5, 6], total: 8, hasNext: true),
          );
        }
        return online
            ? json(200, modulesPage([6, 7, 8], page: 2, total: 8))
            : offline(request);
      }),
    );

    // Six rows are too few to scroll on the test screen, so the next page is
    // asked for at once, and fails.
    expect(find.widgetWithText(AppButton, 'Try again'), findsOneWidget);
    expect(_rows(), findsNWidgets(6));
    online = true;
    await tester.tap(find.widgetWithText(AppButton, 'Try again'));
    await tester.pumpAndSettle();

    expect(_titles(tester), [
      for (var order = 1; order <= 8; order++) moduleTitle(order),
    ]);
    // page 1; page 2 failed (attempted twice: a broken connection gets one more
    // try); page 2 once more on "Try again"
    expect(app.api.count('GET', learnModulesPath), 4);
  });

  testWidgets('a module shows its title, linked Articles in served order and '
      'its source, and nothing for a null objective or body (P3)', (
    tester,
  ) async {
    await _start(tester, location: AppRoutes.learnModule(moduleId(7)));

    expect(find.byType(LearnModuleScreen), findsOneWidget);
    expect(find.text('Module 7'), findsOneWidget); // the app bar
    expect(find.text('[Fixture module 7]'), findsOneWidget);
    expect(find.text('Objective'), findsNothing);
    final articles = tester.widgetList<LinkedArticleItem>(
      find.byType(LinkedArticleItem),
    );
    expect([for (final a in articles) a.article.number], ['31A', '31B', '31C']);
    expect(find.text('Article 31A · III'), findsOneWidget);
    expect(find.text('Article 31D'), findsNothing);
    await tester.scrollUntilVisible(find.text('Fixture document'), 200);
    expect(find.text('Version: 1 May 2026'), findsOneWidget);
    expect(find.text('In force from: 1 May 2026'), findsOneWidget);
  });

  testWidgets('an authored objective and body are shown exactly as served', (
    tester,
  ) async {
    await _start(
      tester,
      location: AppRoutes.learnModule(moduleId(2)),
      script: (api) => api.on(
        'GET',
        modulePath(2),
        (_) => json(
          200,
          moduleDetail(
            2,
            objective: 'Fixture objective.',
            body: 'Fixture body.',
          ),
        ),
      ),
    );

    expect(find.text('Objective'), findsOneWidget);
    expect(find.text('Fixture objective.'), findsOneWidget);
    expect(find.text('Fixture body.'), findsOneWidget);
  });

  testWidgets('a module with no linked, served Article says so', (
    tester,
  ) async {
    await _start(
      tester,
      location: AppRoutes.learnModule(moduleId(4)),
      script: (api) => api.on(
        'GET',
        modulePath(4),
        (_) => json(200, moduleDetail(4, articles: const [])),
      ),
    );

    expect(
      find.text('No verified Articles are linked to this module yet.'),
      findsOneWidget,
    );
    expect(find.byType(LinkedArticleItem), findsNothing);
  });

  testWidgets('a module the server does not serve offers "Back to Learn", '
      'which returns to the list (A5)', (tester) async {
    final app = await _start(tester);
    app.api.on(
      'GET',
      modulePath(3),
      (_) => json(404, envelope('RESOURCE_NOT_FOUND')),
    );

    await tester.tap(find.text('Fixture module 3'));
    await tester.pumpAndSettle();
    expect(find.widgetWithText(AppButton, 'Try again'), findsNothing);
    await tester.tap(find.widgetWithText(AppButton, 'Back to Learn'));
    await tester.pumpAndSettle();

    expect(find.byType(LearnScreen), findsOneWidget);
    expect(_rows(), findsNWidgets(8));
  });

  testWidgets('a module that fails to load can be retried in place', (
    tester,
  ) async {
    var online = false; // offline until the user retries
    await _start(
      tester,
      location: AppRoutes.learnModule(moduleId(1)),
      script: (api) => api.on(
        'GET',
        modulePath(1),
        (request) => online ? json(200, moduleDetail(1)) : offline(request),
      ),
    );

    online = true;
    await tester.tap(find.widgetWithText(AppButton, 'Try again'));
    await tester.pumpAndSettle();

    expect(find.text('Fixture module 1'), findsOneWidget);
  });
}
