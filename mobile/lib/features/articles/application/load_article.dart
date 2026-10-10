/// Load-Article use case — REQ-FE-001; ADR 0012 (D-M1, mobile contract).
///
/// The `UseCase` layer for one Article's detail. Thin on purpose, like
/// `LoadArticles`: it forwards to the repository, and gives the rules that
/// will grow here (the offline cache, section 31) a home that is not the
/// Notifier and not the widget.
library;

import 'package:dio/dio.dart';

import '../domain/article_detail.dart';
import '../domain/article_repository.dart';

class LoadArticle {
  const LoadArticle(this._repository);

  final ArticleRepository _repository;

  /// Fetches Article [id] with its provenance. Throws `AppError` on failure —
  /// `notFound` for an id the server does not serve — and
  /// `ArticleRequestCancelled` once [cancelToken] is cancelled (REQ-FE-010).
  Future<ArticleDetail> call(String id, {CancelToken? cancelToken}) =>
      _repository.fetchArticle(id, cancelToken: cancelToken);
}
