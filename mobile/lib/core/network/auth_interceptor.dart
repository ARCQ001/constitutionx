/// Bearer authentication and refresh-once — REQ-FE-006; ADR 0011 (Mobile, C8,
/// C10, K2); Stage 9 decisions S9-D3 and S9-D10; S8-D5.
///
/// Every request except sign-in, registration, deletion cancellation and
/// refresh carries the current
/// access token, read from [ActiveSession] in memory. A 401 ends a session only
/// when its code says so — `AUTH_SESSION_EXPIRED` or `AUTH_TOKEN_INVALID`, or
/// no readable code at all — never because of the status or the
/// `WWW-Authenticate` challenge alone: a wrong password is also a 401 with a
/// challenge, and it is the request's own answer (S8-D5).
///
/// Such a 401 on a request that carried a token is retried exactly once: with
/// the newer token if another request has already refreshed, otherwise after
/// the one shared refresh. The retry is marked, so its own 401 is final. A
/// refused refresh fails the request as an expired session; an unavailable one
/// fails it with the retryable error that stopped the refresh.
///
/// A request marked with [ownBearerExtra] carries that access token instead of
/// the session's, and is never refreshed or retried: it is how tokens issued
/// but never held (an account switch the user cancelled) end on the server.
///
/// A request marked with an owner ([requestOwnerExtra], the session `sub` that
/// queued it) is refused before it is sent — every attempt, the retry after a
/// refresh included — unless the current session belongs to that owner. One
/// user's queued work is therefore never sent under another user's session.
library;

import 'package:dio/dio.dart';

import '../errors/app_error.dart';
import '../security/session_owner.dart';
import '../security/token_store.dart';
import 'api_error_mapper.dart';
import 'idempotency.dart';
import 'token_refresher.dart';

/// The paths that never carry a token and never lead to a refresh (S9-D3).
const unauthenticatedPaths = {
  '/auth/login',
  '/auth/register',
  '/auth/deletion/cancel', // a pending deletion has no session (§47.1)
  refreshPath,
};

/// Marks a request that carries its own access token (see the library note).
const ownBearerExtra = 'cx_own_bearer';

const _sessionEndingCodes = {'AUTH_SESSION_EXPIRED', 'AUTH_TOKEN_INVALID'};
const _sentToken = 'cx_bearer'; // the access token this attempt carried
const _retried = 'cx_retried'; // this attempt is the one retry

typedef Retry = Future<Response<Object?>> Function(RequestOptions options);

class AuthInterceptor extends Interceptor {
  AuthInterceptor({
    required ActiveSession session,
    required TokenRefresher refresher,
    required Retry retry,
  }) : _session = session,
       _refresher = refresher,
       _retry = retry;

  final ActiveSession _session;
  final TokenRefresher _refresher;
  final Retry _retry;

  @override
  void onRequest(RequestOptions options, RequestInterceptorHandler handler) {
    options.headers.remove('Authorization');
    options.extra.remove(_sentToken);
    final own = options.extra[ownBearerExtra];
    if (own is String) {
      // Never the session's token, and no refresh: [_sentToken] stays unset.
      options.headers['Authorization'] = 'Bearer $own';
      return handler.next(options);
    }
    final owner = options.extra[requestOwnerExtra];
    if (owner != null && sessionOwnerOf(_session.tokens) != owner) {
      return handler.reject(
        DioException(
          requestOptions: options,
          error: const AppError(AppErrorCode.authSessionExpired),
        ),
      );
    }
    final token = _session.tokens?.accessToken;
    if (token != null && !_isUnauthenticated(options)) {
      options.headers['Authorization'] = 'Bearer $token';
      options.extra[_sentToken] = token;
    }
    handler.next(options);
  }

  @override
  Future<void> onError(
    DioException err,
    ErrorInterceptorHandler handler,
  ) async {
    final options = err.requestOptions;
    final sent = options.extra[_sentToken];
    if (sent is! String ||
        options.extra[_retried] == true ||
        !_endsSession(err.response)) {
      return handler.next(err);
    }
    final current = _session.tokens?.accessToken;
    if (current == null || current == sent) {
      switch (await _refresher.refresh()) {
        case Refreshed():
          break;
        case RefreshRejected():
          return handler.next(err);
        case RefreshUnavailable(:final error):
          return handler.next(
            DioException(requestOptions: options, error: error),
          );
      }
    }
    // Cancelled while waiting: its caller has gone, so it is not sent again.
    if (options.cancelToken?.isCancelled ?? false) return handler.next(err);
    try {
      handler.resolve(
        await _retry(
          options.copyWith(extra: {...options.extra, _retried: true}),
        ),
      );
    } on DioException catch (retryError) {
      handler.next(retryError);
    }
  }

  static bool _isUnauthenticated(RequestOptions options) {
    final path = options.uri.path;
    return unauthenticatedPaths.any(path.endsWith);
  }

  static bool _endsSession(Response<Object?>? response) {
    if (response?.statusCode != 401) return false;
    final code = envelopeCode(response?.data);
    return code == null || _sessionEndingCodes.contains(code);
  }
}
