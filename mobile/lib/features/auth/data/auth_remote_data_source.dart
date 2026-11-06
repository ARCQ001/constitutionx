/// The auth endpoints over HTTP — REQ-FE-001; ADR 0011 (K1, F7).
///
/// The `RemoteDataSource` layer: requests and raw answers, nothing more. It
/// uses the app's one API client, so every call carries a request id, and
/// logout also gets the bearer and the refresh-once handling. Sign-in never
/// carries a bearer and never leads to a refresh (S9-D3).
library;

import 'package:dio/dio.dart';

import '../../../core/network/auth_interceptor.dart';
import 'auth_dtos.dart';

const loginPath = '/auth/login';
const logoutPath = '/auth/logout';
const cancelDeletionPath = '/auth/deletion/cancel';

class AuthRemoteDataSource {
  const AuthRemoteDataSource(this._dio);

  final Dio _dio;

  /// `POST /auth/login`: the answer's `data`, a `TokenPair` (K1). Throws
  /// `DioException`.
  Future<Object?> login(
    LoginRequest request, {
    CancelToken? cancelToken,
  }) async {
    final response = await _dio.post<Object?>(
      loginPath,
      data: request.toJson(),
      cancelToken: cancelToken,
    );
    return switch (response.data) {
      {'data': final Object? data} => data,
      _ => null,
    };
  }

  /// `POST /auth/deletion/cancel` with the sign-in credentials: the answer's
  /// `data`, a `TokenPair` (§47.1). Throws `DioException`.
  Future<Object?> cancelDeletion(
    LoginRequest request, {
    CancelToken? cancelToken,
  }) async {
    final response = await _dio.post<Object?>(
      cancelDeletionPath,
      data: request.toJson(),
      cancelToken: cancelToken,
    );
    return switch (response.data) {
      {'data': final Object? data} => data,
      _ => null,
    };
  }

  /// `POST /auth/logout`, answered 204 with no body. With [bearer], that
  /// access token is sent instead of the session's (tokens never held).
  /// Throws `DioException`.
  Future<void> logout(LogoutRequest request, {String? bearer}) async {
    await _dio.post<Object?>(
      logoutPath,
      data: request.toJson(),
      options: bearer == null ? null : Options(extra: {ownBearerExtra: bearer}),
    );
  }
}
