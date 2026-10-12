/// One quiz, from answering to its result — REQ-FE-003; section 22
/// (REQ-QZ-001, REQ-QZ-003, REQ-QZ-005); spec v3.4 REQ-QZ-006; ADR 0014.
///
/// Submission rules:
///
/// - The quiz version and the answers are captured into one exact body, and
///   one key is made for the attempt, both stored before the first send. A
///   second tap while sending does nothing; a second submission of the same
///   attempt reuses the stored key and body, so it can never make a second
///   attempt.
/// - An answer that may not have arrived (offline, timeout, unavailable, rate
///   limited) leaves the attempt stored, its answers locked, and offers to send
///   the same request again — after a restart too. A new key is made only when
///   the user explicitly starts a new attempt.
/// - `CONFLICT_QUIZ_CHANGED` explains the change and offers a deliberate
///   reload; `CONFLICT_IDEMPOTENCY_KEY_REUSED` is shown as a conflict, never
///   resolved by swapping the key silently. Either way nothing was recorded.
/// - Nothing is graded here and no XP is invented: the result is the server's.
/// - An attempt is never sent without the user asking: nothing is queued.
library;

import 'dart:async';

import 'package:flutter/foundation.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../../core/cache/owner_changed.dart';
import '../../../core/errors/app_error.dart';
import '../../../core/security/session_owner.dart';
import '../../../shared/models/view_state.dart';
import '../../progress/application/progress_controller.dart';
import '../data/quiz_wire.dart';
import '../data/quiz_submission_store.dart';
import '../domain/quiz.dart';
import '../domain/quiz_repository.dart';
import 'quiz_list_controller.dart';

/// Where a submission stands.
sealed class Submission {
  const Submission();
}

/// Answering; nothing sent for this attempt.
final class SubmissionIdle extends Submission {
  const SubmissionIdle();
}

/// The request is in flight; answers are locked.
final class SubmissionSending extends Submission {
  const SubmissionSending();
}

/// It may or may not have arrived. Answers stay locked; "Send again" repeats
/// the same request. [restored] when found on opening the quiz. While
/// [waiting], the server asked for time (`Retry-After`) and nothing is sent.
final class SubmissionUncertain extends Submission {
  const SubmissionUncertain(
    this.message, {
    this.restored = false,
    this.waiting = false,
  });

  final String message;
  final bool restored;
  final bool waiting;
}

/// Refused as it stands; nothing was recorded.
final class SubmissionRefused extends Submission {
  const SubmissionRefused(this.error);

  final AppError error;
}

/// The session ended; the attempt waits for the same user to sign in.
final class SubmissionSessionEnded extends Submission {
  const SubmissionSessionEnded();
}

/// Graded by the server.
final class SubmissionGraded extends Submission {
  const SubmissionGraded(this.result, {required this.replayed});

  final QuizAttemptResult result;
  final bool replayed;
}

@immutable
class QuizSessionState {
  const QuizSessionState({
    this.quiz = const ViewState.initial(),
    this.choices = const {},
    this.submission = const SubmissionIdle(),
  });

  final ViewState<QuizDetail> quiz;
  final Map<String, Choice> choices;
  final Submission submission;

  /// Answers may change only while nothing is in flight or uncertain.
  bool get canEdit =>
      submission is SubmissionIdle || submission is SubmissionRefused;

  /// Every question answered (at least one option where options are asked).
  bool get isComplete => switch (quiz) {
    ViewSuccess(:final data) => data.questions.every(
      (q) => switch (choices[q.id]) {
        OptionsChoice(:final optionIds) => optionIds.isNotEmpty,
        BooleanChoice() => true,
        null => false,
      },
    ),
    _ => false,
  };

  QuizSessionState copyWith({
    ViewState<QuizDetail>? quiz,
    Map<String, Choice>? choices,
    Submission? submission,
  }) => QuizSessionState(
    quiz: quiz ?? this.quiz,
    choices: choices ?? this.choices,
    submission: submission ?? this.submission,
  );
}

final quizSessionControllerProvider = NotifierProvider.autoDispose
    .family<QuizSessionController, QuizSessionState, String>(
      QuizSessionController.new,
    );

class QuizSessionController extends Notifier<QuizSessionState> {
  QuizSessionController(this.quizId);

  final String quizId;

  /// Not sent again before this instant: the server's `Retry-After`.
  DateTime? _notBefore;
  Timer? _waitEnds;

  @override
  QuizSessionState build() {
    ref.onDispose(() => _waitEnds?.cancel());
    return const QuizSessionState();
  }

  /// Loads the quiz, then restores an attempt whose answer is not yet known.
  Future<void> load() async {
    state = state.copyWith(quiz: const ViewState.loading());
    try {
      final detail = await ref.read(quizRepositoryProvider).fetchQuiz(quizId);
      if (!ref.mounted) return;
      state = state.copyWith(quiz: ViewState.success(detail));
      await _restore();
    } on QuizRequestCancelled {
      // Not cancelled by this controller.
    } on AppError catch (error) {
      if (!ref.mounted) return;
      state = state.copyWith(
        quiz: ViewState.error(
          message: error.message,
          retryable: error.isRetryable,
        ),
      );
    }
  }

  Future<void> _restore() async {
    final owner = ref.read(sessionOwnerProvider)();
    if (owner == null) return;
    final pending = await ref
        .read(quizSubmissionStoreProvider)
        .find(owner, quizId);
    if (pending == null || !ref.mounted) return;
    final notBefore = pending.notBefore;
    final waiting =
        notBefore != null && ref.read(quizClockProvider)().isBefore(notBefore);
    state = state.copyWith(
      choices: choicesOf(pending.payload),
      submission: SubmissionUncertain(
        'Your last answers may not have reached us.',
        restored: true,
        waiting: waiting,
      ),
    );
    if (waiting) _waitUntil(notBefore);
  }

  /// Sets [questionId]'s choice. Ignored while answers are locked.
  void choose(String questionId, Choice choice) {
    if (!state.canEdit) return;
    state = state.copyWith(
      choices: {...state.choices, questionId: choice},
      submission: const SubmissionIdle(),
    );
  }

  /// Submits the attempt, or sends a stored one again. Safe to call twice.
  Future<void> submit() async {
    final detail = switch (state.quiz) {
      ViewSuccess(:final data) => data,
      _ => null,
    };
    if (detail == null || state.submission is SubmissionSending) return;
    if (state.submission is SubmissionGraded) return;
    final notBefore = _notBefore;
    if (notBefore != null &&
        ref.read(quizClockProvider)().isBefore(notBefore)) {
      return; // the server asked for time: no manual send before then
    }
    // A stored attempt is sent as stored, even if the quiz as loaded now has
    // other questions: the server then returns its result or says the quiz
    // changed, and either answer resolves it.
    final resending = state.submission is SubmissionUncertain;
    if (!resending && !state.isComplete) return;
    final owner = ref.read(sessionOwnerProvider)();
    if (owner == null) {
      state = state.copyWith(submission: const SubmissionSessionEnded());
      return;
    }
    // Read before awaiting: they must work even if the screen goes away.
    final store = ref.read(quizSubmissionStoreProvider);
    final repository = ref.read(quizRepositoryProvider);
    final now = ref.read(quizClockProvider)();
    final currentOwner = ref.read(sessionOwnerProvider);
    state = state.copyWith(submission: const SubmissionSending());
    final PendingSubmission pending;
    try {
      pending = await store.begin(
        owner: owner,
        quizId: quizId,
        payload: submissionPayload(detail.version, state.choices),
        now: now,
        isCurrent: () => currentOwner() == owner,
      );
    } on OwnerChanged {
      if (ref.mounted) {
        state = state.copyWith(submission: const SubmissionSessionEnded());
      }
      return;
    }
    final outcome = await repository.submit(
      quizId: quizId,
      key: pending.key,
      payload: pending.payload,
      owner: owner,
    );
    final next = switch (outcome) {
      SubmitGraded(:final result, :final replayed) => SubmissionGraded(
        result,
        replayed: replayed,
      ),
      SubmitUncertain(:final error, :final retryAfter) => SubmissionUncertain(
        error.message,
        waiting: retryAfter != null,
      ),
      SubmitRefused(:final error) => SubmissionRefused(error),
      SubmitSessionEnded() => const SubmissionSessionEnded(),
    };
    if (outcome is SubmitGraded || outcome is SubmitRefused) {
      await store.finish(owner, quizId); // the answer is known
    }
    DateTime? until;
    if (outcome case SubmitUncertain(:final retryAfter?)) {
      // Stored with the attempt, so a restart cannot skip the wait.
      until = ref.read(quizClockProvider)().add(retryAfter);
      await store.throttle(owner, quizId, until);
    }
    if (!ref.mounted) return;
    state = state.copyWith(submission: next);
    if (until != null) _waitUntil(until);
    if (outcome is SubmitGraded) {
      // XP and completion are re-read from the server, never added here.
      final progress = ref.read(progressControllerProvider.notifier);
      progress.refreshSummary();
    }
  }

  void _waitUntil(DateTime until) {
    _notBefore = until;
    _waitEnds?.cancel();
    var left = until.difference(ref.read(quizClockProvider)());
    if (left.isNegative) left = Duration.zero;
    _waitEnds = Timer(left, () {
      _notBefore = null;
      if (!ref.mounted) return;
      if (state.submission case SubmissionUncertain(:final message)) {
        state = state.copyWith(submission: SubmissionUncertain(message));
      }
    });
  }

  /// Clears the answers for a new attempt after the server refused the last
  /// one (nothing was recorded, and its stored row is already gone).
  ///
  /// Never while an attempt's outcome is unknown: its stored key and body are
  /// the only way to recover a result the server may already have recorded,
  /// so that attempt is only ever sent again, never dropped here.
  Future<void> startOver() async {
    if (state.submission is! SubmissionRefused) return;
    state = state.copyWith(choices: {}, submission: const SubmissionIdle());
  }

  /// After a result: a new attempt on the quiz as it is now.
  Future<void> takeAgain() async {
    state = const QuizSessionState();
    await load();
  }

  /// After `quizChanged`: the user chose to load the current version.
  Future<void> reload() => takeAgain();
}
