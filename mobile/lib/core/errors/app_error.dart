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
library;

import 'package:flutter/foundation.dart';

/// The error codes this client understands — section 34 and section 9.3, plus
/// the four that ADR 0011 (K2) adds for the auth endpoints.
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
  validationFailed;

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
    AppErrorCode.offline => "You're offline. Showing saved content.",
    AppErrorCode.notFound => "We couldn't find what you were looking for.",
    // ADR 0011 (K2): the backend catalog's wording, verbatim.
    AppErrorCode.invalidCredentials => 'The email or password is incorrect.',
    AppErrorCode.accountDisabled => 'This account has been disabled.',
    AppErrorCode.accountDeletionPending =>
      "This account is scheduled for deletion and can't be used.",
    AppErrorCode.validationFailed =>
      "Some of the information sent isn't valid.",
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
    AppErrorCode.accountDisabled => false,
    AppErrorCode.accountDeletionPending => false,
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

  /// The only string that may be rendered to a user.
  String get message => code.message;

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
