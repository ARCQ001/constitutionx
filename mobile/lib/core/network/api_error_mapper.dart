/// Request failures as user-safe errors — section 34 (REQ-ERR-001); ADR 0011
/// (K2 mobile catalog); Stage 9 decision S9-D5; section 9.8 (REQ-API-013).
///
/// The content reads' not-found codes (`ARTICLE_NOT_FOUND`, `CASE_NOT_FOUND`,
/// `INSTITUTION_NOT_FOUND`, `CONCEPT_NOT_FOUND`) are [AppErrorCode.notFound],
/// which no retry can fix, so a detail screen offers a way back instead of
/// "Try again" (ADR 0007).
///
/// A response is judged by its error envelope's `code`; one without a readable
/// envelope (a proxy's page, an empty body) by its status. Codes this client
/// has no entry for become [AppErrorCode.internal]. A connection that never
/// reached the server is [AppErrorCode.offline]; a server too slow to answer is
/// [AppErrorCode.upstreamUnavailable]. A request its caller cancelled is not an
/// error the user should see, so it maps to nothing.
library;

import 'package:dio/dio.dart';

import '../errors/app_error.dart';

/// The [AppError] [error] stands for, or null when the caller cancelled it.
AppError? appErrorFor(DioException error) {
  final carried = error.error;
  if (carried is AppError) return carried; // already decided (S9-D4)
  return switch (error.type) {
    DioExceptionType.cancel => null,
    DioExceptionType.connectionError ||
    DioExceptionType.connectionTimeout => const AppError(AppErrorCode.offline),
    DioExceptionType.sendTimeout || DioExceptionType.receiveTimeout =>
      const AppError(AppErrorCode.upstreamUnavailable),
    DioExceptionType.badResponse => AppError(_forResponse(error.response)),
    DioExceptionType.badCertificate ||
    DioExceptionType.transformTimeout ||
    DioExceptionType.unknown => const AppError(AppErrorCode.internal),
  };
}

/// The envelope's `code`, if the body is a section 9.2 error envelope.
String? envelopeCode(Object? body) => switch (body) {
  {'error': {'code': final String code}} => code,
  _ => null,
};

AppErrorCode _forResponse(Response<Object?>? response) {
  final code = envelopeCode(response?.data);
  return code == null ? _forStatus(response?.statusCode) : _forCode(code);
}

AppErrorCode _forCode(String code) => switch (code) {
  'AUTH_SESSION_EXPIRED' ||
  'AUTH_TOKEN_INVALID' => AppErrorCode.authSessionExpired,
  'AUTH_INVALID_CREDENTIALS' => AppErrorCode.invalidCredentials,
  'FORBIDDEN_ACCOUNT_DISABLED' => AppErrorCode.accountDisabled,
  'FORBIDDEN_ACCOUNT_DELETION_PENDING' => AppErrorCode.accountDeletionPending,
  'CONFLICT_EMAIL_ALREADY_REGISTERED' => AppErrorCode.emailAlreadyRegistered,
  'CONFLICT_INVALID_TRANSITION' => AppErrorCode.invalidTransition,
  'CONFLICT_IDEMPOTENCY_KEY_REUSED' => AppErrorCode.idempotencyKeyReused,
  'CONFLICT_QUIZ_CHANGED' => AppErrorCode.quizChanged,
  'AI_INSUFFICIENT_EVIDENCE' => AppErrorCode.aiInsufficientEvidence,
  'AI_CITATION_VALIDATION_FAILED' => AppErrorCode.aiCitationValidationFailed,
  'AI_UPSTREAM_TIMEOUT' => AppErrorCode.aiUpstreamTimeout,
  'VALIDATION_FAILED' => AppErrorCode.validationFailed,
  'RATE_LIMITED' => AppErrorCode.rateLimited,
  'UPSTREAM_UNAVAILABLE' => AppErrorCode.upstreamUnavailable,
  'RESOURCE_NOT_FOUND' ||
  'ARTICLE_NOT_FOUND' ||
  'CASE_NOT_FOUND' ||
  'INSTITUTION_NOT_FOUND' ||
  'CONCEPT_NOT_FOUND' => AppErrorCode.notFound,
  // INTERNAL_ERROR, and every code without an entry here (K2).
  _ => AppErrorCode.internal,
};

AppErrorCode _forStatus(int? status) => switch (status) {
  400 => AppErrorCode.validationFailed,
  401 => AppErrorCode.authSessionExpired,
  404 => AppErrorCode.notFound,
  429 => AppErrorCode.rateLimited,
  502 || 503 || 504 => AppErrorCode.upstreamUnavailable,
  _ => AppErrorCode.internal,
};
