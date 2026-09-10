/// Articles repository contract — REQ-FE-001.
///
/// The `Repository` layer of `Widget -> Notifier -> UseCase -> Repository ->
/// RemoteDataSource -> API`. It is expressed purely in domain entities: no
/// `Response`, no `Map<String, dynamic>`, no envelope. Phase 5 adds the remote
/// data source and maps the section 9.2 envelope onto these types, and nothing
/// above this line changes when it does.
///
/// Deliberately no wire contract is assumed here. Section 9.7 lists
/// `GET /articles`, but its request and response shapes are settled in Phase 5;
/// guessing them now would bake an unverified API contract into the domain.
library;

import 'article_summary.dart';

/// Reads Articles. Implementations map their own failures to [AppError]
/// before returning, so callers never see a transport exception.
///
/// See `lib/core/errors/app_error.dart`.
abstract interface class ArticleRepository {
  /// Returns one page of Articles.
  ///
  /// [page] is 1-based and [pageSize] defaults to the 20 fixed by section 30.1
  /// and REQ-API-006. Throws `AppError` on failure.
  Future<List<ArticleSummary>> fetchArticles({int page, int pageSize});
}
