/// Progress repository contract — REQ-FE-001; section 24; spec v3.4 §9.5/§9.6.
///
/// Reads leave as domain entities or an `AppError`. Sending an event returns a
/// [SendOutcome] instead of throwing, because what the queue must do next
/// depends on exactly how a send ended: confirmed, worth retrying (and when),
/// impossible as it stands, or stopped by the session ending.
library;

import 'package:dio/dio.dart';

import '../../../core/errors/app_error.dart';
import 'progress.dart';

abstract interface class ProgressRepository {
  /// One page of the caller's items, latest change first. Throws `AppError`.
  Future<ProgressPage> fetchProgress({
    int page,
    int pageSize,
    CancelToken? cancelToken,
  });

  /// The caller's XP total and streak. Throws `AppError`.
  Future<GamificationSummary> fetchSummary({CancelToken? cancelToken});

  /// Sends one queued event: [payload] is the exact stored body, [key] its
  /// stored `Idempotency-Key`, and [owner] the user it may be sent for. Never
  /// throws for a failed send: see [SendOutcome].
  Future<SendOutcome> sendEvent({
    required String key,
    required String payload,
    required String owner,
  });
}

/// How one send ended.
sealed class SendOutcome {
  const SendOutcome();
}

/// The server holds the event; [result] is its answer (new or replayed).
final class SendConfirmed extends SendOutcome {
  const SendConfirmed(this.result);

  final ProgressEventResult result;
}

/// Not known to be held: offline, a timeout, the service unavailable, or a
/// rate limit. Send again later — not before [retryAfter] when the server
/// said so (`Retry-After`).
final class SendTransient extends SendOutcome {
  const SendTransient(this.error, {this.retryAfter});

  final AppError error;
  final Duration? retryAfter;
}

/// The server refused the event as it stands (validation, content no longer
/// served, a key conflict). Sending it again would end the same way.
final class SendRejected extends SendOutcome {
  const SendRejected(this.error);

  final AppError error;
}

/// The session ended, or it is not the session of the event's owner. The
/// event waits for its owner to sign in again.
final class SendSessionEnded extends SendOutcome {
  const SendSessionEnded();
}

/// A request cancelled because its screen went away (REQ-FE-010).
final class ProgressRequestCancelled implements Exception {
  const ProgressRequestCancelled();
}
