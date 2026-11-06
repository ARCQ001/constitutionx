// The quiz screen — section 22 (REQ-QZ-003, REQ-QZ-005), REQ-ERR-003,
// REQ-A11Y-004, REQ-A11Y-005; spec v3.4 REQ-API-014, REQ-QZ-006; ADR 0014.
//
// The whole app, signed in as a user with an owner, over a scripted quiz
// repository and a real in-memory database. Every prompt, option and
// explanation is a visible fixture string.

import 'dart:async';

import 'package:constitutionx/core/errors/app_error.dart';
import 'package:constitutionx/core/routing/app_router.dart';
import 'package:constitutionx/features/quiz/application/quiz_list_controller.dart';
import 'package:constitutionx/features/quiz/domain/quiz_repository.dart';
import 'package:constitutionx/features/quiz/presentation/quiz_question_card.dart';
import 'package:constitutionx/shared/components/app_button.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

import '../support/fake_auth_app.dart';
import '../support/fake_token_store.dart';
import '../support/part_iii_api.dart';
import '../support/progress_fakes.dart';
import '../support/quiz_support.dart';

Future<ScriptedQuizRepository> _open(
  WidgetTester tester, {
  ScriptedQuizRepository? repository,
  Brightness brightness = Brightness.light,
  double textScale = 1,
  double width = 412,
}) async {
  tester.platformDispatcher.platformBrightnessTestValue = brightness;
  tester.platformDispatcher.textScaleFactorTestValue = textScale;
  addTearDown(tester.platformDispatcher.clearAllTestValues);
  tester.view
    ..physicalSize = Size(width * 3, 2400 * textScale)
    ..devicePixelRatio = 3;
  addTearDown(tester.view.reset);
  final repo = repository ?? ScriptedQuizRepository();
  final app = await FakeAuthApp.start(
    access: jwtFor('user-a'),
    overrides: [quizRepositoryProvider.overrideWithValue(repo), ...noProgress],
  );
  await tester.pumpWidget(app.widget);
  await tester.pumpAndSettle();
  appRouter(tester).go(AppRoutes.quiz('quiz-1'));
  await tester.pumpAndSettle();
  return repo;
}

Finder get _submit => find.widgetWithText(AppButton, 'Submit answers');

bool _enabled(WidgetTester tester, Finder button) =>
    tester.widget<AppButton>(button).onPressed != null;

Future<void> _tap(WidgetTester tester, Finder finder) async {
  await tester.ensureVisible(finder);
  await tester.pumpAndSettle();
  await tester.tap(finder);
  await tester.pumpAndSettle();
}

Future<void> _answerAll(WidgetTester tester) async {
  await _tap(tester, find.text('Fixture option b'));
  await _tap(tester, find.text('False'));
}

void main() {
  testWidgets('before submitting, nothing reveals an answer, and submit waits '
      'for every question', (tester) async {
    await _open(tester);

    expect(find.text('Question 1 of 2'), findsOneWidget);
    expect(find.text('Select every answer that applies.'), findsOneWidget);
    for (final revealing in const [
      'Correct',
      'Not correct',
      'Correct answer',
      'Fixture explanation',
      'XP',
    ]) {
      expect(find.textContaining(revealing), findsNothing, reason: revealing);
    }
    expect(_enabled(tester, _submit), isFalse);
    expect(find.text('Answer every question to submit.'), findsOneWidget);

    await _tap(tester, find.text('Fixture option b'));
    expect(_enabled(tester, _submit), isFalse);
    await _tap(tester, find.text('False'));
    expect(_enabled(tester, _submit), isTrue);
  });

  testWidgets('choices are announced as checkboxes or radio buttons with '
      'their state', (tester) async {
    final handle = tester.ensureSemantics();
    await _open(tester);
    await _tap(tester, find.text('Fixture option b'));

    expect(
      tester.getSemantics(find.widgetWithText(ChoiceTile, 'Fixture option b')),
      isSemantics(
        label: 'Fixture option b',
        hasCheckedState: true,
        isChecked: true,
        isInMutuallyExclusiveGroup: false,
        hasTapAction: true,
      ),
    );
    expect(
      tester.getSemantics(find.widgetWithText(ChoiceTile, 'True')),
      isSemantics(
        label: 'True',
        hasCheckedState: true,
        isChecked: false,
        isInMutuallyExclusiveGroup: true,
      ),
    );
    handle.dispose();
  });

  testWidgets("the server's result: score, feedback and XP, with a deliberate "
      'retake', (tester) async {
    final repo = await _open(tester);
    await _answerAll(tester);

    await _tap(tester, _submit);

    expect(repo.submitted, hasLength(1));
    expect(find.text('Your result'), findsOneWidget);
    expect(find.text('You earned 12 XP.'), findsOneWidget);
    expect(find.text('Fixture explanation one'), findsOneWidget);
    expect(find.text('Correct answer: True'), findsOneWidget);

    await _tap(tester, find.widgetWithText(AppButton, 'Take the quiz again'));
    expect(_enabled(tester, _submit), isFalse, reason: 'a fresh attempt');
    expect(repo.detailLoads, 2);
  });

  testWidgets('a double tap on submit sends one request', (tester) async {
    final repo = ScriptedQuizRepository()..gate = Completer<void>();
    await _open(tester, repository: repo);
    await _answerAll(tester);
    await tester.ensureVisible(_submit);
    await tester.pumpAndSettle();

    await tester.tap(_submit);
    await tester.pump();
    await tester.tap(_submit, warnIfMissed: false);
    await tester.pump();
    expect(_enabled(tester, _submit), isFalse);
    repo.gate!.complete();
    await tester.pumpAndSettle();

    expect(repo.submitted, hasLength(1));
  });

  testWidgets('an uncertain outcome locks the answers and "Send again" repeats '
      'the same request', (tester) async {
    final repo = ScriptedQuizRepository()..outcomes.add(uncertainOffline);
    await _open(tester, repository: repo);
    await _answerAll(tester);

    await _tap(tester, _submit);

    expect(
      find.textContaining(const AppError(AppErrorCode.offline).message),
      findsOneWidget,
    );
    final tile = tester.widget<ChoiceTile>(
      find.widgetWithText(ChoiceTile, 'True'),
    );
    expect(tile.enabled, isFalse);

    await _tap(tester, find.widgetWithText(AppButton, 'Send again'));

    final [first, second] = repo.submitted;
    expect((second.key, second.payload), (first.key, first.payload));
    expect(find.text('Your result'), findsOneWidget);
  });

  testWidgets('an uncertain outcome offers only "Send again": the attempt '
      'is kept and never counted twice', (tester) async {
    final repo = ScriptedQuizRepository()..outcomes.add(uncertainOffline);
    await _open(tester, repository: repo);
    await _answerAll(tester);
    await _tap(tester, _submit);

    expect(
      find.textContaining('Your answers are kept on this device.'),
      findsOneWidget,
    );
    expect(find.widgetWithText(AppButton, 'Start over'), findsNothing);
    expect(find.widgetWithText(AppButton, 'Submit answers'), findsNothing);
  });

  testWidgets('a rate-limited attempt cannot be sent again until the '
      "server's Retry-After has passed", (tester) async {
    final repo = ScriptedQuizRepository()
      ..outcomes.add(
        const SubmitUncertain(
          AppError(AppErrorCode.rateLimited),
          retryAfter: Duration(seconds: 30),
        ),
      );
    await _open(tester, repository: repo);
    await _answerAll(tester);
    await _tap(tester, _submit);

    final sendAgain = find.widgetWithText(AppButton, 'Send again');
    expect(_enabled(tester, sendAgain), isFalse);
    expect(find.textContaining('once the wait is over'), findsOneWidget);

    await tester.pump(const Duration(seconds: 31));
    await tester.pumpAndSettle();
    expect(_enabled(tester, sendAgain), isTrue);
    await _tap(tester, sendAgain);
    final [first, second] = repo.submitted;
    expect((second.key, second.payload), (first.key, first.payload));
  });

  testWidgets('a changed quiz is explained and reloaded only on request', (
    tester,
  ) async {
    final repo = ScriptedQuizRepository()
      ..outcomes.add(const SubmitRefused(AppError(AppErrorCode.quizChanged)));
    await _open(tester, repository: repo);
    await _answerAll(tester);

    await _tap(tester, _submit);

    expect(
      find.textContaining(
        'This quiz has changed. Reload it before submitting.',
      ),
      findsOneWidget,
    );
    expect(repo.detailLoads, 1);
    await _tap(tester, find.widgetWithText(AppButton, 'Reload quiz'));
    expect(repo.detailLoads, 2);
    expect(_enabled(tester, _submit), isFalse);
  });

  testWidgets('a reused key is shown as a conflict', (tester) async {
    final repo = ScriptedQuizRepository()
      ..outcomes.add(
        const SubmitRefused(AppError(AppErrorCode.idempotencyKeyReused)),
      );
    await _open(tester, repository: repo);
    await _answerAll(tester);

    await _tap(tester, _submit);

    expect(
      find.text(
        'This request key was already used for a different request. '
        'Nothing was recorded.',
      ),
      findsOneWidget,
    );
    expect(
      find.widgetWithText(AppButton, 'Start a new attempt'),
      findsOneWidget,
    );
  });

  testWidgets('a result without its history says so instead of guessing', (
    tester,
  ) async {
    final repo = ScriptedQuizRepository()
      ..outcomes.add(
        SubmitGraded(fixtureResult(history: false), replayed: true),
      );
    await _open(tester, repository: repo);
    await _answerAll(tester);

    await _tap(tester, _submit);

    expect(find.textContaining("aren't available"), findsOneWidget);
    expect(find.textContaining('Correct answer:'), findsNothing);
    expect(find.text('This attempt earned 12 XP.'), findsOneWidget);
  });

  for (final brightness in Brightness.values) {
    testWidgets('${brightness.name}: questions meet the touch-target, '
        'labelling and contrast guidelines', (tester) async {
      final handle = tester.ensureSemantics();
      await _open(tester, brightness: brightness);
      await _tap(tester, find.text('Fixture option b'));

      await expectLater(tester, meetsGuideline(androidTapTargetGuideline));
      await expectLater(tester, meetsGuideline(labeledTapTargetGuideline));
      await expectLater(tester, meetsGuideline(textContrastGuideline));
      handle.dispose();
    });
  }

  testWidgets('at 200% text on a 320 dp phone the quiz and its result fit', (
    tester,
  ) async {
    await _open(tester, textScale: 2, width: 320);
    expect(tester.takeException(), isNull);
    await _answerAll(tester);
    await _tap(tester, _submit);

    expect(find.text('Your result'), findsOneWidget);
    expect(tester.takeException(), isNull);
  });
}
