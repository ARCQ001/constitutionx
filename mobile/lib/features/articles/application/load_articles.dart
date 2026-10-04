/// Load-Articles use case — REQ-FE-001.
///
/// The `UseCase` layer. It is thin on purpose: today it forwards to the
/// repository. It exists because the layering names it, and because the
/// business rules that will live here — ordering, filtering by Part, merging
/// the offline cache (section 31) — have a home that is not the Notifier and
/// not the widget.
library;

import '../domain/article_repository.dart';
import '../domain/article_summary.dart';

class LoadArticles {
  const LoadArticles(this._repository);

  final ArticleRepository _repository;

  /// Fetches one page of Articles. Throws `AppError` on failure.
  ///
  /// Returns the page's items only: paging behaviour arrives with the paged
  /// list (Phase 5 Step 6, commit 4).
  Future<List<ArticleSummary>> call({int page = 1, int pageSize = 20}) async {
    final result = await _repository.fetchArticles(
      page: page,
      pageSize: pageSize,
    );
    return result.items;
  }
}
