/// Single-flight refresh — REQ-FE-006; ADR 0011 (Mobile, D17, K1); Stage 9
/// decisions S9-D4, S9-D6 and S9-D10.
///
/// However many requests need a new access token at once, one call to
/// `/auth/refresh` is made and they all await it. It goes through a Dio without
/// the auth interceptor, so it can never trigger a refresh of its own.
///
/// - **Refreshed:** the rotated pair is stored before anything is retried
///   (S9-D6), unless the session ended while the call was out, in which case
///   the result is dropped (S9-D10).
/// - **Rejected** (the server answered 401 or 400): the session is over. The
///   credentials are cleared and a forced sign-out is signalled.
/// - **Unavailable** (no answer, a timeout, 5xx or 429): the credentials are
///   kept and the caller fails with a retryable error (D17). Nothing retries.
library;

import 'package:dio/dio.dart';

import '../errors/app_error.dart';
import '../security/session_signal.dart';
import '../security/session_tokens.dart';
import '../security/token_store.dart';
import 'api_error_mapper.dart';

const refreshPath = '/auth/refresh';

sealed class RefreshResult {
  const RefreshResult();
}

/// The session has a new access token, [accessToken].
final class Refreshed extends RefreshResult {
  const Refreshed(this.accessToken);

  final String accessToken;

  @override
  String toString() => 'Refreshed()'; // never the token (REQ-FE-007)
}

/// The session is over: the server refused it, or it ended meanwhile.
final class RefreshRejected extends RefreshResult {
  const RefreshRejected();
}

/// No new token this time; the session continues.
final class RefreshUnavailable extends RefreshResult {
  const RefreshUnavailable(this.error);

  final AppError error;
}

class TokenRefresher {
  TokenRefresher({
    required Dio dio,
    required ActiveSession session,
    required SessionSignal signal,
    DateTime Function()? clock,
  }) : _dio = dio,
       _session = session,
       _signal = signal,
       _clock = clock ?? DateTime.now;

  final Dio _dio;
  final ActiveSession _session;
  final SessionSignal _signal;
  final DateTime Function() _clock;
  Future<RefreshResult>? _inFlight;

  /// The one refresh in progress, started if there is none.
  Future<RefreshResult> refresh() =>
      _inFlight ??= _refresh().whenComplete(() => _inFlight = null);

  Future<RefreshResult> _refresh() async {
    final tokens = _session.tokens;
    final generation = _session.generation;
    if (tokens == null) return const RefreshRejected(); // signed out meanwhile
    final Response<Object?> response;
    try {
      response = await _dio.post<Object?>(
        refreshPath,
        data: {'refresh_token': tokens.refreshToken},
      );
    } on DioException catch (error) {
      return _failed(error, generation);
    }
    final SessionTokens rotated;
    try {
      rotated = SessionTokens.fromTokenPair(switch (response.data) {
        {'data': final Object? data} => data,
        _ => null,
      }, receivedAt: _clock());
    } on FormatException {
      return const RefreshUnavailable(AppError(AppErrorCode.internal));
    }
    final update = await _session.rotate(rotated, generation: generation);
    return update == TokenUpdate.discarded
        ? const RefreshRejected()
        : Refreshed(rotated.accessToken);
  }

  Future<RefreshResult> _failed(DioException error, int generation) async {
    final status = error.response?.statusCode;
    if (status == 401 || status == 400) {
      if (generation == _session.generation) {
        try {
          await _session.clear();
        } on Exception {
          // Already signed out in memory. A stored copy left behind holds the
          // refused token, so it is refused again if a cold start sends it.
        }
        _signal.forceSignOut();
      }
      return const RefreshRejected();
    }
    return RefreshUnavailable(
      appErrorFor(error) ?? const AppError(AppErrorCode.internal),
    );
  }
}
