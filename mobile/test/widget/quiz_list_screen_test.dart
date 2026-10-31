// The quiz list — section 22 (REQ-QZ-001), REQ-PERF-003, REQ-ERR-003,
// REQ-UIX-008.
//
// The whole app over the real Quiz repository and network stack; only the
// transport is scripted. Every title is a visible fixture string.

import 'package:constitutionx/core/routing/app_router.dart';
import 'package:constitutionx/features/quiz/data/remote_quiz_repository.dart';
import 'package:constitutionx/features/quiz/presentation/quiz_list_screen.dart';
import 'package:constitutionx/shared/components/app_button.dart';
import 'package:dio/dio.dart';
import 'package:flutter_test/flutter_test.dart';

import '../support/fake_api_adapter.dart';
import '../support/fake_auth_app.dart';
import '../support/fake_token_store.dart';
import '../support/part_iii_api.dart';
import '../support/progress_fakes.dart';
import '../support/progress_api.dart';

Map<String, Object?> _page(int page, {required int count, bool next = false}) =>
    {
      'data': [
        for (var i = 1; i <= count; i++)
          {
            'id': 'quiz-$page-$i',
            'title': 'Fixture quiz $page.$i',
            'topic': 'Fixture topic',
            'difficulty': null,
            'question_count': 3,
          },
      ],
      'meta': {
        'page': page,
        'page_size': 20,
        'total': next ? 40 : count,
        'has_next': next,
      },
    };

int _pageOf(RequestOptions request) =>
    int.parse('${request.queryParameters['page'] ?? 1}');

Future<FakeAuthApp> _open(
  WidgetTester tester,
  ResponseBody Function(RequestOptions request) quizzes,
) async {
  final app = await FakeAuthApp.start(
    access: jwtFor('user-a'),
    overrides: noProgress,
  );
  app.api.on('GET', quizzesPath, quizzes);
  await tester.pumpWidget(app.widget);
  await tester.pumpAndSettle();
  appRouter(tester).go(AppRoutes.quizzes);
  await tester.pumpAndSettle();
  return app;
}

int _asked(FakeApiAdapter api) => api.count('GET', quizzesPath);

void main() {
  testWidgets('the next page is asked for once, on scrolling, and appended', (
    tester,
  ) async {
    final app = await _open(
      tester,
      (request) => _pageOf(request) == 1
          ? json(200, _page(1, count: 20, next: true))
          : json(200, _page(2, count: 3)),
    );

    expect(find.text('Fixture quiz 1.1'), findsOneWidget);
    expect(find.text('Fixture topic · 3 questions'), findsWidgets);
    expect(_asked(app.api), 1);

    await tester.scrollUntilVisible(find.text('Fixture quiz 2.3'), 400);
    await tester.pumpAndSettle();

    expect(_asked(app.api), 2);
    expect(_pageOf(app.api.requests.last), 2);
    expect(find.text('Fixture quiz 2.3'), findsOneWidget);
  });

  testWidgets('a failed next page keeps the list and offers "Try again"', (
    tester,
  ) async {
    var online = false; // the next page is offline until the user retries
    await _open(tester, (request) {
      if (_pageOf(request) == 1) {
        return json(200, _page(1, count: 20, next: true));
      }
      if (!online) offlineRoute(request);
      return json(200, _page(2, count: 2));
    });

    await tester.scrollUntilVisible(
      find.widgetWithText(AppButton, 'Try again'),
      400,
    );
    await tester.pumpAndSettle();
    expect(find.byType(QuizListItem), findsWidgets, reason: 'kept');

    online = true;
    await tester.tap(find.widgetWithText(AppButton, 'Try again'));
    await tester.pumpAndSettle();
    await tester.scrollUntilVisible(find.text('Fixture quiz 2.2'), 400);
    expect(find.text('Fixture quiz 2.2'), findsOneWidget);
  });

  testWidgets('no quizzes is the empty state, and "Check again" asks again', (
    tester,
  ) async {
    final app = await _open(tester, (_) => json(200, _page(1, count: 0)));

    expect(find.text('No quizzes yet'), findsOneWidget);
    await tester.tap(find.widgetWithText(AppButton, 'Check again'));
    await tester.pumpAndSettle();
    expect(_asked(app.api), 2);
  });

  testWidgets('offline is a retryable error that recovers', (tester) async {
    var offline = true;
    await _open(tester, (request) {
      if (offline) offlineRoute(request);
      return json(200, _page(1, count: 1));
    });

    expect(find.widgetWithText(AppButton, 'Try again'), findsOneWidget);
    offline = false;
    await tester.tap(find.widgetWithText(AppButton, 'Try again'));
    await tester.pumpAndSettle();
    expect(find.text('Fixture quiz 1.1'), findsOneWidget);
  });

  testWidgets('a quiz opens in the Quizzes tab, and Back returns to the list', (
    tester,
  ) async {
    await _open(tester, (_) => json(200, _page(1, count: 1)));

    await tester.tap(find.byType(QuizListItem));
    await tester.pumpAndSettle();
    expect(appRouter(tester).state.uri.path, AppRoutes.quiz('quiz-1-1'));

    await tester.pageBack();
    await tester.pumpAndSettle();
    expect(find.byType(QuizListScreen), findsOneWidget);
  });
}
