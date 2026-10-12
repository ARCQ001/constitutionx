// Submitting a quiz attempt — section 22 (REQ-QZ-003, REQ-QZ-005); spec v3.4
// REQ-API-014, REQ-QZ-006; ADR 0014.
//
// The real session controller and submission store over a real SQLite file;
// the repository is scripted. A "restart" closes the database, opens it again
// and builds a new container.

import 'dart:async';
import 'dart:convert';

import 'package:constitutionx/core/errors/app_error.dart';
import 'package:constitutionx/features/progress/application/progress_controller.dart';
import 'package:constitutionx/features/progress/domain/progress.dart';
import 'package:constitutionx/features/quiz/application/quiz_list_controller.dart';
import 'package:constitutionx/features/quiz/application/quiz_session_controller.dart';
import 'package:constitutionx/features/quiz/domain/quiz.dart';
import 'package:constitutionx/features/quiz/domain/quiz_repository.dart';
import 'package:constitutionx/shared/models/view_state.dart';
import 'package:flutter_test/flutter_test.dart';

import '../../../support/progress_queue_support.dart';
import '../../../support/quiz_session_support.dart';
import '../../../support/quiz_support.dart';

void main() {
  test(
    'the exact request: the quiz version and canonical answers, one key',
    () async {
      final app = await openQuizSession();
      app
        ..session.choose('q-1', const OptionsChoice({'b', 'a'}))
        ..session.choose('q-2', const BooleanChoice(true));

      await app.session.submit();

      final sent = app.repository.submitted.single;
      expect(jsonDecode(sent.payload), {
        'version': fixtureVersion,
        'answers': [
          {
            'question_id': 'q-1',
            'option_ids': ['a', 'b'],
          },
          {'question_id': 'q-2', 'boolean': true},
        ],
      });
      expect(RegExp(r'^[A-Za-z0-9._:-]{8,128}$').hasMatch(sent.key), isTrue);
      expect((sent.quizId, sent.owner), ('quiz-1', 'user-a'));
      expect(app.state.submission, isA<SubmissionGraded>());
      expect(await app.db.watchPendingCount('user-a').first, 0);
    },
  );

  test('nothing is submitted until every question is answered', () async {
    final app = await openQuizSession();
    app.session.choose('q-1', const OptionsChoice({'b'}));

    await app.session.submit();

    expect(app.repository.submitted, isEmpty);
    expect(app.state.isComplete, isFalse);
  });

  test('a double tap makes one request', () async {
    final app = await openQuizSession();
    app.answerAll();
    app.repository.gate = Completer<void>();

    final first = app.session.submit();
    final second = app.session.submit();
    await pumpEventQueue();
    app.repository.gate!.complete();
    await Future.wait([first, second]);

    expect(app.repository.submitted, hasLength(1));
  });

  test('an uncertain answer keeps the attempt, locks the answers, and sends '
      'the same key and body again', () async {
    final app = await openQuizSession();
    app.answerAll();
    app.repository.outcomes.add(uncertainOffline);

    await app.session.submit();
    expect(app.state.submission, isA<SubmissionUncertain>());
    expect(app.state.canEdit, isFalse);
    app.session.choose('q-2', const BooleanChoice(true)); // ignored
    expect(app.state.choices['q-2'], const BooleanChoice(false));

    await app.session.submit();

    final [first, second] = app.repository.submitted;
    expect((second.key, second.payload), (first.key, first.payload));
    expect(app.state.submission, isA<SubmissionGraded>());
  });

  test('after a restart, an unanswered attempt is restored and sent again '
      'with its original key', () async {
    final scratch = ScratchDatabase.create();
    final repo = ScriptedQuizRepository()..outcomes.add(uncertainOffline);
    final before = await openQuizSession(scratch: scratch, repo: repo);
    before.answerAll();
    await before.session.submit();
    final original = repo.submitted.single;
    before.container.dispose();
    await before.db.close();

    final after = await openQuizSession(scratch: scratch, repo: repo);

    final restored = after.state.submission as SubmissionUncertain;
    expect(restored.restored, isTrue);
    expect(after.state.choices, {
      'q-1': const OptionsChoice({'b'}),
      'q-2': const BooleanChoice(false),
    });
    repo.outcomes.add(SubmitGraded(fixtureResult(), replayed: true));
    await after.session.submit();
    expect(repo.submitted.last.key, original.key);
    expect(repo.submitted.last.payload, original.payload);
    final graded = after.state.submission as SubmissionGraded;
    expect(graded.replayed, isTrue);
  });

  test('a changed quiz is explained; reloading is the user\'s choice, and '
      'nothing is kept', () async {
    final app = await openQuizSession();
    app.answerAll();
    app.repository.outcomes.add(
      const SubmitRefused(AppError(AppErrorCode.quizChanged)),
    );

    await app.session.submit();

    final refused = app.state.submission as SubmissionRefused;
    expect(refused.error.code, AppErrorCode.quizChanged);
    expect(await app.db.watchPendingCount('user-a').first, 0);
    expect(app.repository.detailLoads, 1, reason: 'no reload until asked');

    await app.session.reload();
    expect(app.repository.detailLoads, 2);
    expect(app.state.choices, isEmpty);
    expect(app.state.submission, isA<SubmissionIdle>());
  });

  test('a key conflict is shown as such; a new attempt has a new key only '
      'when the user starts one', () async {
    final app = await openQuizSession();
    app.answerAll();
    app.repository.outcomes.add(
      const SubmitRefused(AppError(AppErrorCode.idempotencyKeyReused)),
    );
    await app.session.submit();
    final firstKey = app.repository.submitted.single.key;
    expect(
      (app.state.submission as SubmissionRefused).error.code,
      AppErrorCode.idempotencyKeyReused,
    );

    await app.session.startOver();
    app.answerAll();
    await app.session.submit();

    expect(app.repository.submitted.last.key, isNot(firstKey));
  });

  test('an attempt whose outcome is unknown cannot be dropped: starting over '
      'keeps it, and the next send repeats its key and body', () async {
    final app = await openQuizSession();
    app.answerAll();
    app.repository.outcomes.add(uncertainOffline);
    await app.session.submit();
    final first = app.repository.submitted.single;

    await app.session.startOver();

    expect(app.state.submission, isA<SubmissionUncertain>());
    expect(app.state.canEdit, isFalse);
    expect(await app.db.watchPendingCount('user-a').first, 1);
    app.repository.outcomes.add(SubmitGraded(fixtureResult(), replayed: true));
    await app.session.submit();
    final second = app.repository.submitted.last;
    expect((second.key, second.payload), (first.key, first.payload));
    expect((app.state.submission as SubmissionGraded).replayed, isTrue);
  });

  test('killed after the server recorded the attempt but before the row was '
      'removed: reopening recovers the original result, not a second '
      'attempt', () async {
    final scratch = ScratchDatabase.create();
    final repo = ScriptedQuizRepository();
    final before = await openQuizSession(scratch: scratch, repo: repo);
    before.answerAll();
    // The row is written before the send; the process dies before the answer
    // is processed, so the row is never removed. Its answers need not match
    // the quiz as loaded later: the stored body is what is sent.
    final stored = await before.container
        .read(quizSubmissionStoreProvider)
        .begin(
          owner: 'user-a',
          quizId: 'quiz-1',
          payload: '{"version":"$fixtureVersion","answers":[]}',
          now: DateTime.utc(2026, 10, 12, 9),
        );
    before.container.dispose();
    await before.db.close();

    final after = await openQuizSession(scratch: scratch, repo: repo);
    expect(after.state.submission, isA<SubmissionUncertain>());
    repo.outcomes.add(SubmitGraded(fixtureResult(), replayed: true));
    await after.session.submit();

    expect(repo.submitted.single.key, stored.key);
    expect(repo.submitted.single.payload, stored.payload);
    expect((after.state.submission as SubmissionGraded).replayed, isTrue);
    expect(await after.db.watchPendingCount('user-a').first, 0);
  });

  test(
    'a submission that began before sign-out stores and sends nothing',
    () async {
      final app = await openQuizSession();
      app.answerAll();

      final submitting = app.session.submit();
      app.owner = null; // signed out (and purged) before the write ran
      await submitting;

      expect(app.state.submission, isA<SubmissionSessionEnded>());
      expect(app.repository.submitted, isEmpty);
      expect(await app.db.watchPendingCount('user-a').first, 0);
    },
  );

  test('a session that ended keeps the attempt for the same user', () async {
    final app = await openQuizSession();
    app.answerAll();
    app.repository.outcomes.add(const SubmitSessionEnded());

    await app.session.submit();

    expect(app.state.submission, isA<SubmissionSessionEnded>());
    expect(await app.db.watchPendingCount('user-a').first, 1);
  });

  test('a retake after a result is a new attempt with a new key, on the quiz '
      'as it is now', () async {
    final app = await openQuizSession();
    app.answerAll();
    await app.session.submit();
    final firstKey = app.repository.submitted.single.key;

    await app.session.takeAgain();
    app.answerAll();
    await app.session.submit();

    expect(app.repository.detailLoads, 2);
    expect(app.repository.submitted.last.key, isNot(firstKey));
  });

  test(
    'a graded attempt re-reads XP from the server; nothing is added here',
    () async {
      final app = await openQuizSession();
      app.container.listen(progressControllerProvider, (_, _) {});
      app.progress.summary = const GamificationSummary(
        xpTotal: 40,
        streakDays: 2,
      );
      app.answerAll();

      await app.session.submit();
      await pumpEventQueue();

      // The server's total, not 0 + the attempt's 12 XP.
      expect(
        app.container.read(progressControllerProvider).summary,
        const ViewState.success(
          GamificationSummary(xpTotal: 40, streakDays: 2),
        ),
      );
    },
  );
}
