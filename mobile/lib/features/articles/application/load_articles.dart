/// Load-Articles use case — REQ-FE-001.
///
/// The `UseCase` layer. It is thin on purpose: today it forwards to the
/// repository. It exists because the layering names it, and because the
/// business rules that will live here — ordering, filtering by Part, merging
/// the offline cache (section 31) — have a home that is not the Notifier and
/// not the widget.
library;

import 'package:dio/dio.dart';

import '../domain/article_page.dart';
import '../domain/article_repository.dart';

class LoadArticles {
  const LoadArticles(this._repository);

  final ArticleRepository _repository;

  /// Fetches one page of Articles, with the server's own `hasNext` (ADR 0012,
  /// D-M1). Throws `AppError` on failure, and `ArticleRequestCancelled` once
  /// [cancelToken] is cancelled (REQ-FE-010).
  Future<ArticlePage> call({
    int page = 1,
    int pageSize = 20,
    CancelToken? cancelToken,
  }) => _repository.fetchArticles(
    page: page,
    pageSize: pageSize,
    cancelToken: cancelToken,
  );
}
