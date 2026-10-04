/// TEMPORARY Phase 1 repository implementation.
///
/// ============================================================================
/// DELETE THIS FILE IN PHASE 5, when the real remote data source lands.
/// Tracked in `docs/adr/0006-phase1-repository-swap-point.md`.
/// ============================================================================
///
/// Phase 1 builds the architecture and the design system (section 42); the
/// Articles API arrives in Phase 5. This implementation exists so the layering
/// is real and the four states are reachable, without inventing an API.
///
/// It returns an **empty list**, always. It does not fabricate Articles.
/// REQ-AGT-003 forbids inventing Article numbers, and section 41.5 rejects
/// placeholder data left in a production path — so there is no placeholder
/// data here to leak. The screen legitimately renders its empty state until a
/// real data source exists, which is an honest thing for the app to show.
library;

import 'package:dio/dio.dart';

import '../../../core/errors/app_error.dart';
import '../domain/article_detail.dart';
import '../domain/article_page.dart';
import '../domain/article_repository.dart';
import '../domain/article_summary.dart';

class EmptyArticleRepository implements ArticleRepository {
  const EmptyArticleRepository();

  @override
  Future<ArticlePage> fetchArticles({
    int page = 1,
    int pageSize = 20,
    CancelToken? cancelToken,
  }) async {
    return ArticlePage(
      items: const <ArticleSummary>[],
      page: page,
      pageSize: pageSize,
      total: 0,
      hasNext: false,
    );
  }

  /// No Article exists here, so none can be found.
  @override
  Future<ArticleDetail> fetchArticle(String id, {CancelToken? cancelToken}) {
    throw const AppError(AppErrorCode.notFound);
  }
}
