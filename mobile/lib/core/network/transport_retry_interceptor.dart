/// One more attempt for a read whose connection broke before any answer.
///
/// An idle keep-alive connection can be closed by the server (uvicorn after 5 s)
/// a moment before the client reuses it; through `adb reverse` the phone learns
/// of it only when it sends. The request then fails without the server ever
/// judging it, and the screen would wrongly fall back to its offline copy.
/// Idempotent requests (GET, HEAD) are sent once more, on a fresh connection;
/// writes are never repeated here (their own idempotency keys decide a retry).
/// A second failure is reported as usual ([appErrorFor] makes it "offline").
library;

import 'package:dio/dio.dart';

import 'api_error_mapper.dart';

class TransportRetryInterceptor extends Interceptor {
  TransportRetryInterceptor({required this.retry});

  /// Sends [request] again through the full client (fresh request id, bearer).
  final Future<Response<Object?>> Function(RequestOptions request) retry;

  static const _retried = 'transport_retried';

  @override
  Future<void> onError(
    DioException err,
    ErrorInterceptorHandler handler,
  ) async {
    final request = err.requestOptions;
    final idempotent = const {'GET', 'HEAD'}.contains(request.method);
    if (!idempotent ||
        request.extra[_retried] == true ||
        !isBrokenConnection(err)) {
      return handler.next(err);
    }
    request.extra[_retried] = true;
    try {
      handler.resolve(await retry(request));
    } on DioException catch (again) {
      handler.next(again);
    }
  }
}
