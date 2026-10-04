/// Articles screen state — REQ-FE-001, REQ-FE-002, REQ-FE-003.
///
/// The `Notifier` layer. It owns the [ViewState] transitions and nothing else:
/// no HTTP, no formatting, no widget concerns.
library;

import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../../core/errors/app_error.dart';
import '../../../core/network/api_client.dart';
import '../../../shared/models/view_state.dart';
import '../data/articles_remote_data_source.dart';
import '../data/remote_article_repository.dart';
import '../domain/article_repository.dart';
import '../domain/article_summary.dart';
import 'load_articles.dart';

/// The active repository implementation: the API, over the app's one client
/// (request id, bearer, refresh-once — ADR 0011).
///
/// Phase 5 bound it here and deleted the Phase 1 empty implementation in the
/// same change (ADR 0006; ADR 0012, mobile contract).
final articleRepositoryProvider = Provider<ArticleRepository>(
  (ref) => RemoteArticleRepository(
    ArticlesRemoteDataSource(ref.watch(apiClientProvider)),
  ),
);

final loadArticlesProvider = Provider<LoadArticles>(
  (ref) => LoadArticles(ref.watch(articleRepositoryProvider)),
);

typedef ArticlesState = ViewState<List<ArticleSummary>>;

final articlesControllerProvider =
    NotifierProvider<ArticlesController, ArticlesState>(ArticlesController.new);

class ArticlesController extends Notifier<ArticlesState> {
  /// Starts at [ViewInitial]: nothing has been requested yet, which is not the
  /// same as a request in flight (REQ-FE-003).
  @override
  ArticlesState build() => const ViewState.initial();

  /// Loads the first page and maps the outcome onto the union.
  ///
  /// An empty result becomes [ViewEmpty], never `Success([])` — REQ-UIX-009
  /// requires a real empty state, and a success carrying nothing would render
  /// a blank screen instead.
  Future<void> load() async {
    state = const ViewState.loading();
    try {
      final articles = await ref.read(loadArticlesProvider)();
      state = articles.isEmpty
          ? const ViewState.empty()
          : ViewState.success(articles);
    } on AppError catch (error) {
      // Already user-safe (section 34). Nothing else is caught here: an
      // unexpected exception is a defect and must surface, not be swallowed
      // into a friendly message (section 41.5 forbids `except: pass`).
      state = ViewState.error(
        message: error.message,
        retryable: error.isRetryable,
      );
    }
  }
}
