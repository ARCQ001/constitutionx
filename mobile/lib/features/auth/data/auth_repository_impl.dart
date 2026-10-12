/// The auth repository over the API — REQ-FE-001; ADR 0011 (K1, K2); Stage 9
/// decision S9-D5.
///
/// Every failure leaves as an `AppError` from the client catalog, so no
/// transport exception gets past this layer. A cancelled sign-in becomes
/// [SignInCancelled]. A 200 that is not a `TokenPair` is `internal`, so
/// nothing malformed is ever stored or sent.
library;

import 'package:dio/dio.dart';

import '../../../core/errors/app_error.dart';
import '../../../core/network/api_error_mapper.dart';
import '../../../core/security/session_tokens.dart';
import '../domain/auth_repository.dart';
import '../domain/credentials.dart';
import 'auth_dtos.dart';
import 'auth_remote_data_source.dart';

class AuthRepositoryImpl implements AuthRepository {
  AuthRepositoryImpl(this._remote, {DateTime Function()? clock})
    : _clock = clock ?? DateTime.now;

  final AuthRemoteDataSource _remote;
  final DateTime Function() _clock;

  @override
  Future<SessionTokens> signIn(
    Credentials credentials, {
    CancelToken? cancelToken,
  }) async {
    final Object? pair;
    try {
      pair = await _remote.login(
        LoginRequest.from(credentials),
        cancelToken: cancelToken,
      );
    } on DioException catch (error) {
      throw appErrorFor(error) ?? const SignInCancelled();
    }
    try {
      return SessionTokens.fromTokenPair(pair, receivedAt: _clock());
    } on FormatException {
      throw const AppError(AppErrorCode.internal);
    }
  }

  @override
  Future<SessionTokens> cancelDeletion(
    Credentials credentials, {
    CancelToken? cancelToken,
  }) async {
    final Object? pair;
    try {
      pair = await _remote.cancelDeletion(
        LoginRequest.from(credentials),
        cancelToken: cancelToken,
      );
    } on DioException catch (error) {
      throw appErrorFor(error) ?? const SignInCancelled();
    }
    try {
      return SessionTokens.fromTokenPair(pair, receivedAt: _clock());
    } on FormatException {
      throw const AppError(AppErrorCode.internal);
    }
  }

  @override
  Future<void> signOut(SessionTokens tokens) async {
    try {
      await _remote.logout(LogoutRequest(refreshToken: tokens.refreshToken));
    } on DioException catch (error) {
      // Logout is never cancelled, so the mapping always gives an error.
      throw appErrorFor(error) ?? const AppError(AppErrorCode.internal);
    }
  }

  @override
  Future<void> discard(SessionTokens tokens) async {
    try {
      await _remote.logout(
        LogoutRequest(refreshToken: tokens.refreshToken),
        bearer: tokens.accessToken,
      );
    } on DioException catch (error) {
      throw appErrorFor(error) ?? const AppError(AppErrorCode.internal);
    }
  }
}
