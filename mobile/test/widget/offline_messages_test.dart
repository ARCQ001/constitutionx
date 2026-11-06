// Offline wording that matches what the app can do — section 34 (interim
// departure, see `app_error.dart`), REQ-ERR-003, REQ-CACHE-009 spirit.
//
// No offline cache exists yet, so no screen may claim saved content. With
// nothing on screen, offline says to connect and try again, and offers "Try
// again". With rows loaded earlier still on screen, it says those stay and
// more needs a connection. Articles, Learn and Profile, end to end over the
// scripted APIs.

import 'package:constitutionx/core/errors/app_error.dart';
import 'package:constitutionx/core/routing/app_router.dart';
import 'package:constitutionx/features/articles/data/articles_remote_data_source.dart';
import 'package:constitutionx/features/learn/data/learn_remote_data_source.dart';
import 'package:constitutionx/features/learn/presentation/learn_screen.dart';
import 'package:constitutionx/shared/components/app_button.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

import '../support/fake_api_adapter.dart';
import '../support/fake_auth_app.dart';
import '../support/learn_api.dart';
import '../support/part_iii_api.dart';

const _empty = "You're offline. Connect to the internet and try again.";
const _kept =
    "You're offline. What's already shown stays here; connect to the "
    'internet to load more.';

Future<FakeAuthApp> _start(
  WidgetTester tester, {
  required void Function(FakeApiAdapter api) script,
  String location = AppRoutes.articles,
}) async {
  tester.view
    ..physicalSize = const Size(1080, 3200)
    ..devicePixelRatio = 2;
  addTearDown(tester.view.reset);
  final app = await FakeAuthApp.start();
  scriptPartIII(app.api);
  scriptLearn(app.api);
  script(app.api);
  await tester.pumpWidget(app.widget);
  await tester.pumpAndSettle();
  if (location != AppRoutes.articles) {
    appRouter(tester).go(location);
    await tester.pumpAndSettle();
  }
  return app;
}

void _noSavedClaim() {
  expect(find.textContaining('saved'), findsNothing);
  expect(find.textContaining('Saved'), findsNothing);
}

void main() {
  test('the catalog: offline has two truthful wordings; every other code reads '
      'the same with content kept', () {
    expect(AppErrorCode.offline.message, _empty);
    expect(AppErrorCode.offline.messageKeepingContent, _kept);
    for (final code in AppErrorCode.values) {
      if (code == AppErrorCode.offline) continue;
      expect(code.messageKeepingContent, code.message, reason: code.name);
    }
    expect(const AppError(AppErrorCode.offline).messageKeepingContent, _kept);
  });

  testWidgets('Articles, nothing loaded: connect and try again, with "Try '
      'again" that loads the list', (tester) async {
    var online = false; // offline until the user retries
    await _start(
      tester,
      script: (api) => api.on(
        'GET',
        articlesPath,
        (request) => online
            ? json(200, partIIIPage(request.queryParameters['page'] as int))
            : offline(request),
      ),
    );

    expect(find.text(_empty), findsOneWidget);
    _noSavedClaim();
    online = true;
    await tester.tap(find.widgetWithText(AppButton, 'Try again'));
    await tester.pumpAndSettle();
    expect(find.text(_empty), findsNothing);
    expect(find.text('Article 12 · III'), findsOneWidget);
  });

  testWidgets('Articles, rows loaded: they stay, and the message says so', (
    tester,
  ) async {
    await _start(
      tester,
      script: (api) => api.on(
        'GET',
        articlesPath,
        (request) => request.queryParameters['page'] == 1
            ? json(200, partIIIPage(1))
            : offline(request),
      ),
    );
    await tester.scrollUntilVisible(find.text(_kept), 400);

    expect(find.text(_kept), findsOneWidget);
    expect(find.text(_empty), findsNothing);
    _noSavedClaim();
  });

  testWidgets('Learn, nothing loaded: connect and try again', (tester) async {
    await _start(
      tester,
      location: AppRoutes.learn,
      script: (api) => api.on('GET', learnModulesPath, offline),
    );

    expect(find.byType(LearnScreen), findsOneWidget);
    expect(find.text(_empty), findsOneWidget);
    expect(find.widgetWithText(AppButton, 'Try again'), findsOneWidget);
    _noSavedClaim();
  });

  testWidgets('Learn, modules loaded: they stay, and the message says so', (
    tester,
  ) async {
    await _start(
      tester,
      location: AppRoutes.learn,
      script: (api) => api.on(
        'GET',
        learnModulesPath,
        (request) => request.queryParameters['page'] == 1
            ? json(200, modulesPage([1, 2, 3], total: 8, hasNext: true))
            : offline(request),
      ),
    );

    expect(find.byType(LearnModuleListItem), findsNWidgets(3));
    expect(find.text(_kept), findsOneWidget);
    _noSavedClaim();
  });

  testWidgets('a Learn module, nothing loaded: connect and try again', (
    tester,
  ) async {
    await _start(
      tester,
      location: AppRoutes.learnModule(moduleId(7)),
      script: (api) => api.on('GET', modulePath(7), offline),
    );

    expect(find.text(_empty), findsOneWidget);
    _noSavedClaim();
  });

  testWidgets('Profile, nothing loaded: connect and try again', (tester) async {
    await _start(
      tester,
      location: AppRoutes.profile,
      script: (api) => api.on('GET', '/auth/me', offline),
    );

    expect(find.text(_empty), findsOneWidget);
    expect(find.widgetWithText(AppButton, 'Try again'), findsOneWidget);
    _noSavedClaim();
  });
}
