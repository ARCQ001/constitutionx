/// User-facing error catalog — section 34 (REQ-ERR-001, REQ-ERR-002, REQ-ERR-003).
///
/// One catalog, mirroring `backend/app/core/errors.py`. Every message here is
/// safe to render verbatim.
///
/// REQ-ERR-002 forbids exception class names, file paths, line numbers, SQL,
/// provider error codes and internal IDs in user-facing strings. REQ-UIX-010
/// forbids a raw error code as the headline. So the code is kept for logs and
/// telemetry, and only [message] is ever shown.
///
/// REQ-ERR-003: every error state offers a next action, which is what
/// [isRetryable] drives in the UI.
///
/// **Interim departure from section 34 (offline).** Section 34 gives `OFFLINE`
/// one wording, "You're offline. Showing saved content." That is true only once
/// the section 31 offline cache exists, and it does not yet: nothing is saved
/// for offline use. Until it is built, the client says what is actually so, in
/// two states:
///
/// - nothing is on screen ([AppErrorCode.message]): "You're offline. Connect to
///   the internet and try again.";
/// - content loaded earlier in this session is still on screen
///   ([AppErrorCode.messageKeepingContent]): it says that content stays, and
///   that more needs a connection.
///
/// Neither claims saved or queued data. The section 34 wording returns with
/// the offline cache (REQ-CACHE-001–010), which remains required.
library;

import 'package:flutter/foundation.dart';

/// The error codes this client understands — section 34 and section 9.3, plus
/// the five that ADR 0011 (K2) adds for the auth endpoints and the two write
/// conflicts of spec v3.4. The last two are the client's own and never come
/// from the server: a sign-in to another account that the user did not
/// confirm, and one stopped because this device could not remove the other
/// account's saved work (REQ-CACHE-010).
enum AppErrorCode {
  internal,
  upstreamUnavailable,
  rateLimited,
  authSessionExpired,
  offline,
  notFound,
  invalidCredentials,
  accountDisabled,
  accountDeletionPending,
  emailAlreadyRegistered,
  invalidTransition,
  validationFailed,
  idempotencyKeyReused,
  quizChanged,
  aiInsufficientEvidence,
  aiCitationValidationFailed,
  aiUpstreamTimeout,
  accountSwitchCancelled,
  localDataCleanupFailed;

  /// The user-safe message for this code, straight from the section 34 table.
  String get message => switch (this) {
    AppErrorCode.internal =>
      'Something went wrong on our side. Please try again.',
    AppErrorCode.upstreamUnavailable =>
      'The learning service is temporarily unavailable. Please try again shortly.',
    AppErrorCode.rateLimited =>
      "You've made a lot of requests. Please wait a moment and try again.",
    AppErrorCode.authSessionExpired =>
      'Your session expired. Please sign in again.',
    // Interim (see the library comment): no offline cache exists yet.
    AppErrorCode.offline =>
      "You're offline. Connect to the internet and try again.",
    AppErrorCode.notFound => "We couldn't find what you were looking for.",
    // ADR 0011 (K2): the backend catalog's wording, verbatim.
    AppErrorCode.invalidCredentials => 'The email or password is incorrect.',
    AppErrorCode.accountDisabled => 'This account has been disabled.',
    AppErrorCode.accountDeletionPending =>
      "This account is scheduled for deletion and can't be used.",
    AppErrorCode.emailAlreadyRegistered =>
      'An account with this email already exists.',
    // Section 34, verbatim.
    AppErrorCode.invalidTransition =>
      "That option isn't available at this step.",
    AppErrorCode.validationFailed =>
      "Some of the information sent isn't valid.",
    // Spec v3.4 section 34, verbatim.
    AppErrorCode.idempotencyKeyReused =>
      'This request key was already used for a different request.',
    AppErrorCode.quizChanged =>
      'This quiz has changed. Reload it before submitting.',
    // Spec v3.5 section 34 (ADR 0016), verbatim.
    AppErrorCode.aiInsufficientEvidence =>
      "I couldn't find enough source material to answer that reliably.",
    AppErrorCode.aiCitationValidationFailed =>
      "I couldn't verify sources for that answer, so I'm not showing it.",
    AppErrorCode.aiUpstreamTimeout =>
      'The AI Teacher took too long to answer. Please try again.',
    // Client-only (see the enum note).
    AppErrorCode.accountSwitchCancelled =>
      "You weren't signed in. The other account's updates are still on this "
          'device.',
    AppErrorCode.localDataCleanupFailed =>
      "This device couldn't remove the other account's saved updates, so you "
          "weren't signed in. Please try again.",
  };

  /// The message for a failure that leaves earlier content on screen, such as
  /// a next page that could not load. Only [offline] reads differently: what
  /// is shown stays, and more needs a connection. Never a claim of saved data.
  String get messageKeepingContent => switch (this) {
    AppErrorCode.offline =>
      "You're offline. What's already shown stays here; connect to the "
          'internet to load more.',
    _ => message,
  };

  /// Whether retrying the same action could plausibly succeed.
  ///
  /// Drives whether the UI offers "Try again" or a different next step
  /// (REQ-ERR-003). An expired session is not retryable — it needs a sign-in.
  bool get isRetryable => switch (this) {
    AppErrorCode.internal => true,
    AppErrorCode.upstreamUnavailable => true,
    AppErrorCode.rateLimited => true,
    AppErrorCode.offline => true,
    AppErrorCode.notFound => false,
    AppErrorCode.authSessionExpired => false,
    // Correcting what was typed can succeed; an account's state cannot be
    // changed from here (ADR 0011, K2).
    AppErrorCode.invalidCredentials => true,
    AppErrorCode.validationFailed => true,
    // Registering with another email can succeed (K3).
    AppErrorCode.emailAlreadyRegistered => true,
    // The same step cannot become available by repeating it.
    AppErrorCode.invalidTransition => false,
    AppErrorCode.accountDisabled => false,
    AppErrorCode.accountDeletionPending => false,
    // Sending the same request again cannot change the answer: the user
    // reloads the quiz, or starts a new attempt.
    AppErrorCode.idempotencyKeyReused => false,
    AppErrorCode.quizChanged => false,
    // Rephrasing can find sources; a retry can pass validation or finish in time.
    AppErrorCode.aiInsufficientEvidence => true,
    AppErrorCode.aiCitationValidationFailed => true,
    AppErrorCode.aiUpstreamTimeout => true,
    // Signing in again asks again; a cleanup that failed can succeed.
    AppErrorCode.accountSwitchCancelled => true,
    AppErrorCode.localDataCleanupFailed => true,
  };
}

/// A failure that has already been reduced to something safe to display.
///
/// Repositories map transport and parsing failures into this type, so nothing
/// above the data layer ever handles a raw exception.
@immutable
class AppError implements Exception {
  const AppError(this.code);

  final AppErrorCode code;

  /// The only string that may be rendered to a user when nothing else is on
  /// screen.
  String get message => code.message;

  /// The string to render when earlier content stays on screen.
  String get messageKeepingContent => code.messageKeepingContent;

  bool get isRetryable => code.isRetryable;

  @override
  bool operator ==(Object other) => other is AppError && other.code == code;

  @override
  int get hashCode => code.hashCode;

  /// Deliberately omits the message: this is for logs, and the message is
  /// already in the catalog.
  @override
  String toString() => 'AppError(${code.name})';
}
