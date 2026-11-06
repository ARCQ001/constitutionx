/// Quiz repository contract — REQ-FE-001; section 22; spec v3.4 §9.5.
///
/// Reads leave as entities or an `AppError`. A submission returns a
/// [SubmitOutcome], because the screen's next step depends on how it ended:
/// graded, refused as it stands, or not known to have arrived.
library;

import 'package:dio/dio.dart';

import '../../../core/errors/app_error.dart';
import 'quiz.dart';

abstract interface class QuizRepository {
  /// One page of served quizzes. Throws `AppError`.
  Future<QuizPage> fetchQuizzes({
    int page,
    int pageSize,
    CancelToken? cancelToken,
  });

  /// One quiz without its answers. Throws `AppError` (`notFound` for a quiz
  /// that is not served).
  Future<QuizDetail> fetchQuiz(String id, {CancelToken? cancelToken});

  /// Sends one attempt: [payload] is the stored body and [key] its stored
  /// `Idempotency-Key`; [owner] is the user it may be sent for.
  Future<SubmitOutcome> submit({
    required String quizId,
    required String key,
    required String payload,
    required String owner,
  });
}

sealed class SubmitOutcome {
  const SubmitOutcome();
}

/// Graded. [replayed] when the server returned an earlier send's result.
final class SubmitGraded extends SubmitOutcome {
  const SubmitGraded(this.result, {required this.replayed});

  final QuizAttemptResult result;
  final bool replayed;
}

/// Not known to have arrived (offline, timeout, unavailable, rate limited).
/// The same key and body may be sent again; never a new key. [retryAfter] is
/// the server's wait for a 429: nothing is sent again before it passes.
final class SubmitUncertain extends SubmitOutcome {
  const SubmitUncertain(this.error, {this.retryAfter});

  final AppError error;
  final Duration? retryAfter;
}

/// Refused as it stands: the quiz changed (`quizChanged`), the key was used
/// for another request (`idempotencyKeyReused`), the answers or the quiz are
/// not valid. Nothing was recorded.
final class SubmitRefused extends SubmitOutcome {
  const SubmitRefused(this.error);

  final AppError error;
}

/// The session ended; the attempt waits for its owner to sign in again.
final class SubmitSessionEnded extends SubmitOutcome {
  const SubmitSessionEnded();
}

final class QuizRequestCancelled implements Exception {
  const QuizRequestCancelled();
}
