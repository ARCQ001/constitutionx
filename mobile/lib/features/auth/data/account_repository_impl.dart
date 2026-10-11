/// The account repository over the API — REQ-FE-001; ADR 0011 (K1, K2, D6,
/// D7).
///
/// Every failure leaves as an `AppError` from the client catalog, through the
/// one shared mapper, so no transport exception gets past this layer. A
/// cancelled request becomes [AccountRequestCancelled]. A success that does
/// not decode to the contract is `internal`: nothing malformed is shown or
/// acted on.
library;

import 'package:dio/dio.dart';
import 'package:json_annotation/json_annotation.dart';

import '../../../core/errors/app_error.dart';
import '../../../core/network/api_error_mapper.dart';
import '../domain/account.dart';
import '../domain/account_repository.dart';
import 'account_dtos.dart';
import 'account_remote_data_source.dart';

class AccountRepositoryImpl implements AccountRepository {
  const AccountRepositoryImpl(this._remote);

  final AccountRemoteDataSource _remote;

  @override
  Future<UserProfile> register(
    Registration registration, {
    CancelToken? cancelToken,
  }) async {
    final body = await _request(
      () => _remote.register(registration, cancelToken: cancelToken),
    );
    return _profile(body);
  }

  @override
  Future<UserProfile> fetchProfile({CancelToken? cancelToken}) async {
    final body = await _request(
      () => _remote.fetchProfile(cancelToken: cancelToken),
    );
    return _profile(body);
  }

  @override
  Future<UserProfile> updateProfile(
    ProfileUpdate update, {
    CancelToken? cancelToken,
  }) async {
    final body = await _request(
      () => _remote.updateProfile(update, cancelToken: cancelToken),
    );
    return _profile(body);
  }

  @override
  Future<DeletionReceipt> requestDeletion(String password) async {
    final body = await _request(() => _remote.requestDeletion(password));
    return _decode(
      () =>
          DeletionRequestedEnvelopeDto.fromJson(_object(body)).data.toDomain(),
    );
  }

  Future<Object?> _request(Future<Object?> Function() call) async {
    try {
      return await call();
    } on DioException catch (error) {
      throw appErrorFor(error) ?? const AccountRequestCancelled();
    }
  }

  static UserProfile _profile(Object? body) => _decode(
    () => UserProfileEnvelopeDto.fromJson(_object(body)).data.toDomain(),
  );

  static Map<String, dynamic> _object(Object? body) => switch (body) {
    final Map<String, dynamic> map => map,
    _ => throw const FormatException('not a JSON object'),
  };

  static T _decode<T>(T Function() parse) {
    try {
      return parse();
    } on FormatException {
      throw const AppError(AppErrorCode.internal);
    } on CheckedFromJsonException {
      throw const AppError(AppErrorCode.internal);
    } on BadKeyException {
      throw const AppError(AppErrorCode.internal);
    }
  }
}
