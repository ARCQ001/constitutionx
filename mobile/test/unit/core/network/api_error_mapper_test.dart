// Error mapping and the client catalog — section 34 (REQ-ERR-001, REQ-ERR-002,
// REQ-ERR-003); ADR 0011 (K2 mobile catalog); Stage 9 decision S9-D5.

import 'dart:io';

import 'package:constitutionx/core/errors/app_error.dart';
import 'package:constitutionx/core/network/api_error_mapper.dart';
import 'package:dio/dio.dart';
import 'package:flutter_test/flutter_test.dart';

import '../../../support/fake_api_adapter.dart';

final _request = RequestOptions(path: '/me');

DioException _response(int status, Object? body) => DioException.badResponse(
  statusCode: status,
  requestOptions: _request,
  response: Response(requestOptions: _request, statusCode: status, data: body),
);

DioException _of(DioExceptionType type) =>
    DioException(requestOptions: _request, type: type);

void main() {
  group('a response is judged by its envelope code', () {
    const expected = {
      'AUTH_SESSION_EXPIRED': AppErrorCode.authSessionExpired,
      'AUTH_TOKEN_INVALID': AppErrorCode.authSessionExpired,
      'AUTH_INVALID_CREDENTIALS': AppErrorCode.invalidCredentials,
      'FORBIDDEN_ACCOUNT_DISABLED': AppErrorCode.accountDisabled,
      // A step not available now, such as cancelling a deletion twice.
      'CONFLICT_INVALID_TRANSITION': AppErrorCode.invalidTransition,
      // Registration's answer for a registered email (K3).
      'CONFLICT_EMAIL_ALREADY_REGISTERED': AppErrorCode.emailAlreadyRegistered,
      'FORBIDDEN_ACCOUNT_DELETION_PENDING': AppErrorCode.accountDeletionPending,
      'VALIDATION_FAILED': AppErrorCode.validationFailed,
      // Spec v3.4: the two write conflicts.
      'CONFLICT_IDEMPOTENCY_KEY_REUSED': AppErrorCode.idempotencyKeyReused,
      'CONFLICT_QUIZ_CHANGED': AppErrorCode.quizChanged,
      'RATE_LIMITED': AppErrorCode.rateLimited,
      'UPSTREAM_UNAVAILABLE': AppErrorCode.upstreamUnavailable,
      'RESOURCE_NOT_FOUND': AppErrorCode.notFound,
      // The section 9.8 content reads (REQ-API-013).
      'ARTICLE_NOT_FOUND': AppErrorCode.notFound,
      'CASE_NOT_FOUND': AppErrorCode.notFound,
      'INSTITUTION_NOT_FOUND': AppErrorCode.notFound,
      'CONCEPT_NOT_FOUND': AppErrorCode.notFound,
      'INTERNAL_ERROR': AppErrorCode.internal,
      // No client entry: internal (K2's rule for unknown codes).
      'FORBIDDEN_NOT_PERMITTED': AppErrorCode.internal,
      'METHOD_NOT_ALLOWED': AppErrorCode.internal,
      'A_CODE_FROM_THE_FUTURE': AppErrorCode.internal,
    };
    for (final MapEntry(key: code, value: mapped) in expected.entries) {
      test(code, () {
        // The status is deliberately unrelated: the code decides.
        expect(appErrorFor(_response(418, envelope(code))), AppError(mapped));
      });
    }
  });

  group('a response without a readable envelope is judged by its status', () {
    const expected = {
      400: AppErrorCode.validationFailed,
      401: AppErrorCode.authSessionExpired,
      404: AppErrorCode.notFound,
      429: AppErrorCode.rateLimited,
      502: AppErrorCode.upstreamUnavailable,
      503: AppErrorCode.upstreamUnavailable,
      504: AppErrorCode.upstreamUnavailable,
      500: AppErrorCode.internal,
      418: AppErrorCode.internal,
    };
    for (final MapEntry(key: status, value: mapped) in expected.entries) {
      test('$status', () {
        expect(appErrorFor(_response(status, '<html>')), AppError(mapped));
      });
    }

    test('an envelope whose code is not text, or no body at all', () {
      final odd = {
        'error': {'code': 42},
      };
      expect(
        appErrorFor(_response(404, odd)),
        const AppError(AppErrorCode.notFound),
      );
      expect(
        appErrorFor(_response(503, null)),
        const AppError(AppErrorCode.upstreamUnavailable),
      );
      final noResponse = _of(DioExceptionType.badResponse);
      expect(appErrorFor(noResponse), const AppError(AppErrorCode.internal));
    });
  });

  test('a connection that broke before any answer is offline, so a screen '
      'can fall back to its device copy; any other unknown failure is '
      'internal', () {
    DioException unknown(Object cause) => DioException(
      requestOptions: _request,
      type: DioExceptionType.unknown,
      error: cause,
    );
    expect(
      appErrorFor(unknown(const SocketException('Connection reset by peer'))),
      const AppError(AppErrorCode.offline),
    );
    expect(
      appErrorFor(
        unknown(
          const HttpException(
            'Connection closed before full header was '
            'received',
          ),
        ),
      ),
      const AppError(AppErrorCode.offline),
    );
    expect(
      appErrorFor(unknown(const FormatException('bad'))),
      const AppError(AppErrorCode.internal),
    );
  });

  test(
    'every transport failure has its error, and a cancellation has none',
    () {
      const expected = <DioExceptionType, AppErrorCode?>{
        DioExceptionType.cancel: null,
        DioExceptionType.connectionError: AppErrorCode.offline,
        DioExceptionType.connectionTimeout: AppErrorCode.offline,
        DioExceptionType.sendTimeout: AppErrorCode.upstreamUnavailable,
        DioExceptionType.receiveTimeout: AppErrorCode.upstreamUnavailable,
        DioExceptionType.badCertificate: AppErrorCode.internal,
        DioExceptionType.transformTimeout: AppErrorCode.internal,
        DioExceptionType.unknown: AppErrorCode.internal,
      };
      expect(
        expected.keys.toSet()..add(DioExceptionType.badResponse),
        DioExceptionType.values.toSet(),
      ); // every type is decided
      for (final MapEntry(key: type, value: mapped) in expected.entries) {
        final error = appErrorFor(_of(type));
        expect(error?.code, mapped, reason: type.name);
      }
    },
  );

  test('a missing Article cannot be retried: the screen offers a way back '
      '(ADR 0007)', () {
    final error = appErrorFor(_response(404, envelope('ARTICLE_NOT_FOUND')));

    expect(error, const AppError(AppErrorCode.notFound));
    expect(error!.isRetryable, isFalse);
    expect(error.message, "We couldn't find what you were looking for.");
  });

  test('an error already decided is carried through unchanged', () {
    const decided = AppError(AppErrorCode.rateLimited);
    final error = DioException(requestOptions: _request, error: decided);

    expect(appErrorFor(error), same(decided));
  });

  test('envelopeCode reads only a section 9.2 error envelope', () {
    expect(envelopeCode(envelope('RATE_LIMITED')), 'RATE_LIMITED');
    for (final body in <Object?>[
      null,
      '<html>',
      <String, Object?>{},
      {'error': 'RATE_LIMITED'},
      {
        'error': {'code': null},
      },
      ['error'],
    ]) {
      expect(envelopeCode(body), isNull, reason: '$body');
    }
  });

  test('the catalog: each message is user-safe and each code says whether a '
      'retry can help (section 34; ADR 0011, K2)', () {
    const catalog = {
      AppErrorCode.internal: (
        'Something went wrong on our side. Please try again.',
        true,
      ),
      AppErrorCode.upstreamUnavailable: (
        'The learning service is temporarily unavailable. '
            'Please try again shortly.',
        true,
      ),
      AppErrorCode.rateLimited: (
        "You've made a lot of requests. Please wait a moment and try again.",
        true,
      ),
      AppErrorCode.authSessionExpired: (
        'Your session expired. Please sign in again.',
        false,
      ),
      // Interim: no offline cache exists, so nothing claims saved content.
      AppErrorCode.offline: (
        "You're offline. Connect to the internet and try again.",
        true,
      ),
      AppErrorCode.notFound: (
        "We couldn't find what you were looking for.",
        false,
      ),
      AppErrorCode.invalidCredentials: (
        'The email or password is incorrect.',
        true,
      ),
      AppErrorCode.accountDisabled: ('This account has been disabled.', false),
      AppErrorCode.accountDeletionPending: (
        "This account is scheduled for deletion and can't be used.",
        false,
      ),
      AppErrorCode.emailAlreadyRegistered: (
        'An account with this email already exists.',
        true,
      ),
      AppErrorCode.invalidTransition: (
        "That option isn't available at this step.",
        false,
      ),
      AppErrorCode.validationFailed: (
        "Some of the information sent isn't valid.",
        true,
      ),
      // Spec v3.4 section 34, verbatim; neither is fixed by sending again.
      AppErrorCode.idempotencyKeyReused: (
        'This request key was already used for a different request.',
        false,
      ),
      AppErrorCode.quizChanged: (
        'This quiz has changed. Reload it before submitting.',
        false,
      ),
      // Spec v3.5 section 34 (ADR 0016), verbatim; asking again can succeed.
      AppErrorCode.aiInsufficientEvidence: (
        "I couldn't find enough source material to answer that reliably.",
        true,
      ),
      AppErrorCode.aiCitationValidationFailed: (
        "I couldn't verify sources for that answer, so I'm not showing it.",
        true,
      ),
      AppErrorCode.aiUpstreamTimeout: (
        'The AI Teacher took too long to answer. Please try again.',
        true,
      ),
      // The client's own (REQ-CACHE-010): signing in again can succeed.
      AppErrorCode.accountSwitchCancelled: (
        "You weren't signed in. The other account's updates are still on "
            'this device.',
        true,
      ),
      AppErrorCode.localDataCleanupFailed: (
        "This device couldn't remove the other account's saved updates, so "
            "you weren't signed in. Please try again.",
        true,
      ),
    };

    expect(catalog.keys.toSet(), AppErrorCode.values.toSet());
    for (final MapEntry(key: code, value: (message, retryable))
        in catalog.entries) {
      final error = AppError(code);
      expect((error.message, error.isRetryable), (message, retryable));
      expect(error.toString(), 'AppError(${code.name})');
    }
  });
}
