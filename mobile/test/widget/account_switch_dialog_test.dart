// The account-switch question on the sign-in screen — REQ-CACHE-007,
// REQ-CACHE-010, REQ-ERR-003; owner decision (checkpoint close).
//
// The whole app, signed out, over a scripted API and a real in-memory SQLite
// database holding another account's unsynced work. No real account is
// touched.

import 'package:constitutionx/core/cache/app_database.dart';
import 'package:constitutionx/features/auth/presentation/sign_in_screen.dart';
import 'package:constitutionx/features/progress/data/progress_queue_store.dart';
import 'package:constitutionx/features/progress/domain/progress.dart';
import 'package:constitutionx/features/quiz/data/quiz_submission_store.dart';
import 'package:constitutionx/shared/components/app_button.dart';
import 'package:dio/dio.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

import '../support/fake_api_adapter.dart';
import '../support/fake_auth_app.dart';
import '../support/fake_token_store.dart';

final _now = DateTime.utc(2026, 10, 12, 9);

Future<(FakeAuthApp, AppDatabase)> _signedOut(WidgetTester tester) async {
  final db = memoryDatabase();
  addTearDown(db.close);
  await ProgressQueueStore(db).enqueue(
    owner: 'user-a',
    key: const ContentKey(ProgressContent.article, 'article-a'),
    type: ProgressEventType.completed,
    now: _now,
  );
  await QuizSubmissionStore(db).begin(
    owner: 'user-a',
    quizId: 'quiz-1',
    payload: '{"version":"v","answers":[]}',
    now: _now,
  );
  final app = await FakeAuthApp.start(signedIn: false, database: db);
  app.api
    ..on(
      'POST',
      '/auth/login',
      (_) => json(200, tokenPair(jwtFor('user-b'), 'refresh-b')),
    )
    ..on('POST', '/auth/logout', (_) => ResponseBody.fromString('', 204));
  await tester.pumpWidget(app.widget);
  await tester.pumpAndSettle();
  return (app, db);
}

Future<void> _signIn(WidgetTester tester) async {
  await tester.enterText(find.byType(TextField).at(0), 'b@example.test');
  await tester.enterText(find.byType(TextField).at(1), 'fixture password');
  await tester.tap(find.widgetWithText(AppButton, 'Sign in'));
  // The form shows its progress while the question is open, so it never
  // settles: step frames until the dialog is up.
  for (var i = 0; i < 10; i++) {
    await tester.pump(const Duration(milliseconds: 100));
  }
}

void main() {
  testWidgets('signing in as another account asks first; Cancel keeps the '
      'work and says so, and nothing is held', (tester) async {
    final (app, db) = await _signedOut(tester);

    await _signIn(tester);

    expect(find.text('Switch account?'), findsOneWidget);
    expect(find.textContaining('2 updates'), findsOneWidget);
    expect(
      find.textContaining('could then no longer be shown on this device'),
      findsOneWidget,
    );
    await tester.tap(find.text('Cancel'));
    await tester.pumpAndSettle();

    expect(find.byType(SignInScreen), findsOneWidget);
    expect(
      find.text(
        "You weren't signed in. The other account's updates are still on this "
        'device.',
      ),
      findsOneWidget,
    );
    expect(await db.watchPendingCount('user-a').first, 2);
    expect(app.store.stored, isNull);
  });

  testWidgets('confirming discards the other account\'s work, then signs in', (
    tester,
  ) async {
    final (app, db) = await _signedOut(tester);

    await _signIn(tester);
    await tester.tap(find.text('Discard and sign in'));
    await tester.pumpAndSettle();

    expect(find.byType(SignInScreen), findsNothing);
    expect(await db.watchPendingCount('user-a').first, 0);
    expect(app.store.stored?.accessToken, jwtFor('user-b'));
  });
}
