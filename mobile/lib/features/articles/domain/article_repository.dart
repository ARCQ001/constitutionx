/// Articles repository contract — REQ-FE-001; section 9.8 (REQ-API-013).
///
/// The `Repository` layer of `Widget -> Notifier -> UseCase -> Repository ->
/// RemoteDataSource -> API`. It is expressed purely in domain entities: no
/// `Response`, no `Map<String, dynamic>`, no envelope.
///
/// ADR 0012, D-M1 — an approved deviation from ADR 0006, which expected this
/// interface to survive Phase 5 unchanged: a page now carries the server's
/// `has_next` ([ArticlePage]) instead of a bare list, and one Article can be
/// read with its provenance ([fetchArticle]). Recorded in the Phase 5 results
/// addendum.
library;

import 'package:dio/dio.dart';

import 'article_detail.dart';
import 'article_page.dart';

/// Reads served Articles. Implementations map their own failures to
/// [AppError] before returning, so callers never see a transport exception.
/// A request whose [CancelToken] was cancelled ends in
/// [ArticleRequestCancelled] instead: nobody is waiting for it.
///
/// See `lib/core/errors/app_error.dart`.
abstract interface class ArticleRepository {
  /// One page of Articles, in the server's order.
  ///
  /// [page] is 1-based and [pageSize] defaults to the 20 fixed by section 30.1
  /// and REQ-API-006. Throws `AppError` on failure.
  Future<ArticlePage> fetchArticles({
    int page,
    int pageSize,
    CancelToken? cancelToken,
  });

  /// One Article with its source. An Article the server does not serve is
  /// `AppError(AppErrorCode.notFound)`, which no retry can fix.
  Future<ArticleDetail> fetchArticle(String id, {CancelToken? cancelToken});
}

/// A request cancelled because its screen went away (REQ-FE-010). Nobody is
/// waiting for its answer, so it is not an error to show.
final class ArticleRequestCancelled implements Exception {
  const ArticleRequestCancelled();
}
