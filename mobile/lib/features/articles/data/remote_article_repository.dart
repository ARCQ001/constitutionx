/// The Articles repository over the API — REQ-FE-001; section 9.8; ADR 0012
/// (D-M1); ADR 0006 (the swap point).
///
/// Every failure leaves as an `AppError` from the client catalog, through the
/// one shared mapper (`appErrorFor`), so no transport exception gets past this
/// layer: a 404 `ARTICLE_NOT_FOUND` is `notFound`, which no retry can fix. A
/// cancelled request becomes [ArticleRequestCancelled]. A 200 that does not
/// decode to the section 9.8 contract is `internal`: nothing malformed is
/// ever shown.
library;

import 'package:dio/dio.dart';
import 'package:json_annotation/json_annotation.dart';

import '../../../core/errors/app_error.dart';
import '../../../core/network/api_error_mapper.dart';
import '../domain/article_detail.dart';
import '../domain/article_page.dart';
import '../domain/article_repository.dart';
import 'articles_dtos.dart';
import 'articles_remote_data_source.dart';

class RemoteArticleRepository implements ArticleRepository {
  const RemoteArticleRepository(this._remote);

  final ArticlesRemoteDataSource _remote;

  @override
  Future<ArticlePage> fetchArticles({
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
    return _decode(() => ArticlesPageDto.fromJson(_object(body)).toDomain());
  }

  @override
  Future<ArticleDetail> fetchArticle(
    String id, {
    CancelToken? cancelToken,
  }) async {
    final body = await _request(
      () => _remote.fetchArticle(id, cancelToken: cancelToken),
    );
    return _decode(
      () => ArticleDetailEnvelopeDto.fromJson(_object(body)).data.toDomain(),
    );
  }

  Future<Object?> _request(Future<Object?> Function() call) async {
    try {
      return await call();
    } on DioException catch (error) {
      throw appErrorFor(error) ?? const ArticleRequestCancelled();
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
