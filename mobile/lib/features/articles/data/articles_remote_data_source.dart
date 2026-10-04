/// The Articles endpoints over HTTP — REQ-FE-001, REQ-FE-010; section 9.8.
///
/// The `RemoteDataSource` layer: requests and raw answers, nothing more. It
/// uses the app's one API client, so every call carries a request id and the
/// bearer, with refresh-once on a 401 (ADR 0011). Every call takes a
/// [CancelToken], so a screen can cancel what it started when it goes away.
library;

import 'package:dio/dio.dart';

const articlesPath = '/articles';

class ArticlesRemoteDataSource {
  const ArticlesRemoteDataSource(this._dio);

  final Dio _dio;

  /// `GET /articles?page=&page_size=`: the whole envelope, `data` and `meta`.
  /// Throws `DioException`.
  Future<Object?> fetchPage({
    required int page,
    required int pageSize,
    CancelToken? cancelToken,
  }) async {
    final response = await _dio.get<Object?>(
      articlesPath,
      queryParameters: {'page': page, 'page_size': pageSize},
      cancelToken: cancelToken,
    );
    return response.data;
  }

  /// `GET /articles/{id}`: the whole envelope. Throws `DioException`.
  Future<Object?> fetchArticle(String id, {CancelToken? cancelToken}) async {
    final response = await _dio.get<Object?>(
      '$articlesPath/${Uri.encodeComponent(id)}',
      cancelToken: cancelToken,
    );
    return response.data;
  }
}
