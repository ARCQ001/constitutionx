/// The Progress repository over the API — REQ-FE-001; section 24; spec v3.4
/// §9.5 (REQ-API-014) and §9.6; ADR 0014.
///
/// Requests go through the app's one client (request id, bearer, refresh once
/// on a 401). An event is sent with its stored `Idempotency-Key` and its exact
/// stored body, marked with its owner so the network layer refuses to send it
/// under any other session. How a send ended is classified for the queue:
///
/// - 200 → [SendConfirmed] (a replay included);
/// - offline, a timeout, 5xx, 429 → [SendTransient], with the server's
///   `Retry-After` for a 429;
/// - an expired session, or another user's session → [SendSessionEnded];
/// - 400, 404, a key conflict and any other refusal → [SendRejected];
/// - a 200 that does not decode → [SendTransient] (`internal`): the server may
///   well hold the event, and the same key will return it again.
library;

import 'package:dio/dio.dart';

import '../../../core/errors/app_error.dart';
import '../../../core/network/api_error_mapper.dart';
import '../../../core/network/idempotency.dart';
import '../../../core/network/retry_after.dart';
import '../domain/progress.dart';
import '../domain/progress_repository.dart';
import 'progress_wire.dart';

const progressEventsPath = '/progress/events';
const progressPath = '/progress';
const summaryPath = '/gamification/summary';

class RemoteProgressRepository implements ProgressRepository {
  const RemoteProgressRepository(this._dio);

  final Dio _dio;

  @override
  Future<ProgressPage> fetchProgress({
    int page = 1,
    int pageSize = 100,
    CancelToken? cancelToken,
  }) async {
    final body = await _read(
      () => _dio.get<Object?>(
        progressPath,
        queryParameters: {'page': page, 'page_size': pageSize},
        cancelToken: cancelToken,
      ),
    );
    return _decode(() => progressPageFromJson(body));
  }

  @override
  Future<GamificationSummary> fetchSummary({CancelToken? cancelToken}) async {
    final body = await _read(
      () => _dio.get<Object?>(summaryPath, cancelToken: cancelToken),
    );
    return _decode(() => summaryFromJson(body));
  }

  @override
  Future<SendOutcome> sendEvent({
    required String key,
    required String payload,
    required String owner,
  }) async {
    final Response<Object?> response;
    try {
      response = await _dio.post<Object?>(
        progressEventsPath,
        data: payload,
        options: Options(
          headers: {idempotencyHeader: key},
          extra: {requestOwnerExtra: owner},
        ),
      );
    } on DioException catch (error) {
      return _classify(error);
    }
    try {
      return SendConfirmed(eventResultFromJson(response.data));
    } on FormatException {
      return const SendTransient(AppError(AppErrorCode.internal));
    }
  }

  static SendOutcome _classify(DioException error) {
    final appError = appErrorFor(error);
    if (appError == null) {
      // Not cancellable from the queue; treat as not sent.
      return const SendTransient(AppError(AppErrorCode.offline));
    }
    return switch (appError.code) {
      AppErrorCode.authSessionExpired => const SendSessionEnded(),
      AppErrorCode.offline ||
      AppErrorCode.upstreamUnavailable ||
      AppErrorCode.internal => SendTransient(appError),
      AppErrorCode.rateLimited => SendTransient(
        appError,
        retryAfter: retryAfterOf(error.response),
      ),
      _ => SendRejected(appError),
    };
  }

  Future<Object?> _read(Future<Response<Object?>> Function() call) async {
    try {
      return (await call()).data;
    } on DioException catch (error) {
      throw appErrorFor(error) ?? const ProgressRequestCancelled();
    }
  }

  static T _decode<T>(T Function() parse) {
    try {
      return parse();
    } on FormatException {
      throw const AppError(AppErrorCode.internal);
    }
  }
}
