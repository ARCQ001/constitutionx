// The server's Retry-After on a quiz attempt survives a restart — section 22
// (REQ-QZ-005), section 9.6; spec v3.4 REQ-API-014.
//
// The real session controller and submission store over a real SQLite file,
// with the app's clock set by the test. A "restart" closes the database, opens
// the same file again and builds a new container.

import 'package:constitutionx/core/errors/app_error.dart';
import 'package:constitutionx/features/quiz/application/quiz_session_controller.dart';
import 'package:constitutionx/features/quiz/domain/quiz_repository.dart';
import 'package:flutter_test/flutter_test.dart';

import '../../../support/progress_queue_support.dart';
import '../../../support/quiz_session_support.dart';
import '../../../support/quiz_support.dart';

void main() {
  test(
    "the server's Retry-After is kept with the attempt: after a restart "
    '"Send again" still waits for it, then repeats the same key and body',
    () async {
      final scratch = ScratchDatabase.create();
      final repo = ScriptedQuizRepository()
        ..outcomes.add(
          const SubmitUncertain(
            AppError(AppErrorCode.rateLimited),
            retryAfter: Duration(seconds: 30),
          ),
        );
      final start = DateTime.utc(2026, 10, 12, 9);
      final before = await openQuizSession(
        scratch: scratch,
        repo: repo,
        now: start,
      );
      before.answerAll();
      await before.session.submit();
      final first = repo.submitted.single;
      expect((before.state.submission as SubmissionUncertain).waiting, isTrue);
      before.container.dispose();
      await before.db.close();

      // Reopened 10 s later: still inside the server's wait.
      final after = await openQuizSession(
        scratch: scratch,
        repo: repo,
        now: start.add(const Duration(seconds: 10)),
      );
      final restored = after.state.submission as SubmissionUncertain;
      expect((restored.restored, restored.waiting), (true, true));
      await after.session.submit();
      expect(repo.submitted, hasLength(1), reason: 'the wait was not bypassed');

      after.now = start.add(const Duration(seconds: 30));
      await after.session.submit();
      final second = repo.submitted.last;
      expect((second.key, second.payload), (first.key, first.payload));
      expect(after.state.submission, isA<SubmissionGraded>());
    },
  );

  test(
    'an attempt reopened after its wait has passed can be sent at once',
    () async {
      final scratch = ScratchDatabase.create();
      final repo = ScriptedQuizRepository()
        ..outcomes.add(
          const SubmitUncertain(
            AppError(AppErrorCode.rateLimited),
            retryAfter: Duration(seconds: 30),
          ),
        );
      final start = DateTime.utc(2026, 10, 12, 9);
      final before = await openQuizSession(
        scratch: scratch,
        repo: repo,
        now: start,
      );
      before.answerAll();
      await before.session.submit();
      before.container.dispose();
      await before.db.close();

      final after = await openQuizSession(
        scratch: scratch,
        repo: repo,
        now: start.add(const Duration(minutes: 5)),
      );
      expect((after.state.submission as SubmissionUncertain).waiting, isFalse);
      await after.session.submit();
      expect(repo.submitted, hasLength(2));
    },
  );
}
