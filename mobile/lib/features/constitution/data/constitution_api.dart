/// The whole-Constitution endpoints over HTTP — ADR 0019 (proposed).
///
/// Requests and the envelopes' `data`, nothing more. The app's one API client
/// adds the request id and bearer, with refresh-once on a 401 (ADR 0011). Only
/// [summary] reaches an AI model, and only on the user's tap: reading,
/// navigation and search work without Gemini quota.
library;

import 'package:dio/dio.dart';

import '../domain/constitution.dart';

class ConstitutionApi {
  const ConstitutionApi(this._dio);

  final Dio _dio;

  Future<Json> _data(
    String path, {
    Map<String, Object?>? query,
    CancelToken? cancel,
  }) async {
    final response = await _dio.get<Object?>(
      path,
      queryParameters: query,
      cancelToken: cancel,
    );
    final body = response.data;
    if (body is Json && body['data'] is Json) return body['data'] as Json;
    throw const FormatException('not an envelope with an object');
  }

  Future<Json> outline({CancelToken? cancel}) =>
      _data('/constitution', cancel: cancel);

  Future<Json> offlinePack({CancelToken? cancel}) =>
      _data('/constitution/offline', cancel: cancel);

  Future<Json> unit(String id, {CancelToken? cancel}) =>
      _data('/constitution/units/${Uri.encodeComponent(id)}', cancel: cancel);

  Future<Json> article(String id, {CancelToken? cancel}) => _data(
    '/constitution/articles/${Uri.encodeComponent(id)}',
    cancel: cancel,
  );

  Future<Json> explanation(String articleId, {CancelToken? cancel}) => _data(
    '/constitution/articles/${Uri.encodeComponent(articleId)}/explanation',
    cancel: cancel,
  );

  Future<Json> unitExplanation(String unitId, {CancelToken? cancel}) => _data(
    '/constitution/units/${Uri.encodeComponent(unitId)}/explanation',
    cancel: cancel,
  );

  /// "Summarize with AI": generated on the server from the canonical Article.
  Future<Json> summary(String articleId, String language) async {
    final response = await _dio.post<Object?>(
      '/constitution/articles/${Uri.encodeComponent(articleId)}/summary',
      data: {'language': language},
      // A first summary is one model call; the server caps it at its own timeout.
      options: Options(receiveTimeout: const Duration(seconds: 60)),
    );
    final body = response.data;
    if (body is Json && body['data'] is Json) return body['data'] as Json;
    throw const FormatException('not an envelope with an object');
  }

  Future<Json> search(String query, {CancelToken? cancel}) =>
      _data('/constitution/search', query: {'q': query}, cancel: cancel);

  Future<List<Json>> bookmarks({CancelToken? cancel}) async {
    final response = await _dio.get<Object?>('/bookmarks', cancelToken: cancel);
    final body = response.data;
    if (body is Json && body['data'] is List) {
      return [for (final item in body['data'] as List) item as Json];
    }
    throw const FormatException('not an envelope with a list');
  }

  Future<void> addBookmark(String type, String id) =>
      _dio.put<Object?>('/bookmarks/$type/${Uri.encodeComponent(id)}');

  Future<void> removeBookmark(String type, String id) =>
      _dio.delete<Object?>('/bookmarks/$type/${Uri.encodeComponent(id)}');
}
