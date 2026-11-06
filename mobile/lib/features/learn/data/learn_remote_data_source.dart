/// The Learn endpoints over HTTP — REQ-FE-001, REQ-FE-010; ADR 0013 ("API
/// contract").
///
/// The `RemoteDataSource` layer: requests and raw answers, nothing more. It
/// uses the app's one API client, so every call carries a request id and the
/// bearer, with refresh-once on a 401 (ADR 0011). Every call takes a
/// [CancelToken], so a screen can cancel what it started when it goes away.
library;

import 'package:dio/dio.dart';

const learnModulesPath = '/learn/modules';

class LearnRemoteDataSource {
  const LearnRemoteDataSource(this._dio);

  final Dio _dio;

  /// `GET /learn/modules?page=&page_size=`: the whole envelope. Throws
  /// `DioException`.
  Future<Object?> fetchPage({
    required int page,
    required int pageSize,
    CancelToken? cancelToken,
  }) async {
    final response = await _dio.get<Object?>(
      learnModulesPath,
      queryParameters: {'page': page, 'page_size': pageSize},
      cancelToken: cancelToken,
    );
    return response.data;
  }

  /// `GET /learn/modules/{id}`: the whole envelope. Throws `DioException`.
  Future<Object?> fetchModule(String id, {CancelToken? cancelToken}) async {
    final response = await _dio.get<Object?>(
      '$learnModulesPath/${Uri.encodeComponent(id)}',
      cancelToken: cancelToken,
    );
    return response.data;
  }
}
