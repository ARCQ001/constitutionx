/// The account endpoints over HTTP — REQ-FE-001, REQ-FE-010; ADR 0011 (K1).
///
/// The `RemoteDataSource` layer: requests and raw answers, nothing more.
/// Registration never carries a bearer and never leads to a refresh (S9-D3);
/// `/auth/me` gets the bearer and the refresh-once handling of the app's one
/// API client.
library;

import 'package:dio/dio.dart';

import '../domain/account.dart';
import 'account_dtos.dart';

const registerPath = '/auth/register';
const mePath = '/auth/me';

class AccountRemoteDataSource {
  const AccountRemoteDataSource(this._dio);

  final Dio _dio;

  /// `POST /auth/register`: the whole envelope. Throws `DioException`.
  Future<Object?> register(
    Registration registration, {
    CancelToken? cancelToken,
  }) async {
    final response = await _dio.post<Object?>(
      registerPath,
      data: registerBody(registration),
      cancelToken: cancelToken,
    );
    return response.data;
  }

  /// `GET /auth/me`: the whole envelope. Throws `DioException`.
  Future<Object?> fetchProfile({CancelToken? cancelToken}) async {
    final response = await _dio.get<Object?>(mePath, cancelToken: cancelToken);
    return response.data;
  }

  /// `PATCH /auth/me`: the whole envelope. Throws `DioException`.
  Future<Object?> updateProfile(
    ProfileUpdate update, {
    CancelToken? cancelToken,
  }) async {
    final response = await _dio.patch<Object?>(
      mePath,
      data: updateProfileBody(update),
      cancelToken: cancelToken,
    );
    return response.data;
  }

  /// `DELETE /auth/me` with the password in the body (D6): the whole
  /// envelope. Throws `DioException`.
  Future<Object?> requestDeletion(String password) async {
    final response = await _dio.delete<Object?>(
      mePath,
      data: deleteAccountBody(password),
    );
    return response.data;
  }
}
