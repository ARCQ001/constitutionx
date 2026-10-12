/// The Quiz repository over the API — REQ-FE-001; section 22; spec v3.4.
///
/// An attempt is sent with its stored key and exact body, marked with its
/// owner so the network layer refuses it under any other session. A 201 or a
/// 200 (a repeated key) is graded; offline, a timeout, 5xx and 429 are
/// uncertain; a 409, 400 or 404 is refused; an expired or foreign session ends
/// it. A success that does not decode is uncertain: the same key returns it.
library;

import 'package:dio/dio.dart';

import '../../../core/errors/app_error.dart';
import '../../../core/network/api_error_mapper.dart';
import '../../../core/network/idempotency.dart';
import '../../../core/network/retry_after.dart';
import '../domain/quiz.dart';
import '../domain/quiz_repository.dart';
import 'quiz_wire.dart';

const quizzesPath = '/quizzes';

String quizPath(String id) => '$quizzesPath/${Uri.encodeComponent(id)}';

String attemptsPath(String id) => '${quizPath(id)}/attempts';

class RemoteQuizRepository implements QuizRepository {
  const RemoteQuizRepository(this._dio);

  final Dio _dio;

  @override
  Future<QuizPage> fetchQuizzes({
    int page = 1,
    int pageSize = 20,
    CancelToken? cancelToken,
  }) async {
    final body = await _read(
      () => _dio.get<Object?>(
        quizzesPath,
        queryParameters: {'page': page, 'page_size': pageSize},
        cancelToken: cancelToken,
      ),
    );
    return _decode(() => quizPageFromJson(body));
  }

  @override
  Future<QuizDetail> fetchQuiz(String id, {CancelToken? cancelToken}) async {
    final body = await _read(
      () => _dio.get<Object?>(quizPath(id), cancelToken: cancelToken),
    );
    return _decode(() => quizDetailFromJson(body));
  }

  @override
  Future<SubmitOutcome> submit({
    required String quizId,
    required String key,
    required String payload,
    required String owner,
  }) async {
    final Response<Object?> response;
    try {
      response = await _dio.post<Object?>(
        attemptsPath(quizId),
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
      final (result, replayed) = attemptResultFromJson(response.data);
      return SubmitGraded(result, replayed: replayed);
    } on FormatException {
      return const SubmitUncertain(AppError(AppErrorCode.internal));
    }
  }

  static SubmitOutcome _classify(DioException error) {
    final appError = appErrorFor(error);
    if (appError == null) {
      return const SubmitUncertain(AppError(AppErrorCode.offline));
    }
    return switch (appError.code) {
      AppErrorCode.authSessionExpired => const SubmitSessionEnded(),
      AppErrorCode.offline ||
      AppErrorCode.upstreamUnavailable ||
      AppErrorCode.internal => SubmitUncertain(appError),
      AppErrorCode.rateLimited => SubmitUncertain(
        appError,
        retryAfter: retryAfterOf(error.response) ?? defaultRetryAfter,
      ),
      _ => SubmitRefused(appError),
    };
  }

  Future<Object?> _read(Future<Response<Object?>> Function() call) async {
    try {
      return (await call()).data;
    } on DioException catch (error) {
      throw appErrorFor(error) ?? const QuizRequestCancelled();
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
