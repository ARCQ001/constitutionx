/// The Learn repository over the API — REQ-FE-001; ADR 0013 ("API contract",
/// A5).
///
/// Every failure leaves as an `AppError` from the client catalog, through the
/// one shared mapper (`appErrorFor`), so no transport exception gets past this
/// layer: a 404 `RESOURCE_NOT_FOUND` is `notFound`, which no retry can fix. A
/// cancelled request becomes [LearnRequestCancelled]. A 200 that does not
/// decode to the contract is `internal`: nothing malformed is ever shown.
library;

import 'package:dio/dio.dart';
import 'package:json_annotation/json_annotation.dart';

import '../../../core/errors/app_error.dart';
import '../../../core/network/api_error_mapper.dart';
import '../domain/learn_module.dart';
import '../domain/learn_repository.dart';
import 'learn_dtos.dart';
import 'learn_remote_data_source.dart';

class RemoteLearnRepository implements LearnRepository {
  const RemoteLearnRepository(this._remote);

  final LearnRemoteDataSource _remote;

  @override
  Future<LearnModulePage> fetchModules({
    int page = 1,
    int pageSize = 20,
    CancelToken? cancelToken,
  }) async {
    final body = await _request(
      () => _remote.fetchPage(
        page: page,
        pageSize: pageSize,
        cancelToken: cancelToken,
      ),
    );
    return _decode(
      () => LearnModulesPageDto.fromJson(_object(body)).toDomain(),
    );
  }

  @override
  Future<LearnModuleDetail> fetchModule(
    String id, {
    CancelToken? cancelToken,
  }) async {
    final body = await _request(
      () => _remote.fetchModule(id, cancelToken: cancelToken),
    );
    return _decode(
      () =>
          LearnModuleDetailEnvelopeDto.fromJson(_object(body)).data.toDomain(),
    );
  }

  Future<Object?> _request(Future<Object?> Function() call) async {
    try {
      return await call();
    } on DioException catch (error) {
      throw appErrorFor(error) ?? const LearnRequestCancelled();
    }
  }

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
