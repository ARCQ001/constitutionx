/// Articles screen state — REQ-FE-001, REQ-FE-002, REQ-FE-003.
///
/// The `Notifier` layer. It owns the [ViewState] transitions and nothing else:
/// no HTTP, no formatting, no widget concerns.
///
/// Paging (REQ-PERF-003; ADR 0012, D-M1) is a sub-state of Success: see
/// [ArticleList]. One request is in flight at a time, under a [CancelToken]
/// cancelled when the controller is disposed — a sign-out purge (REQ-CACHE-010)
/// — or when a newer request supersedes it (REQ-FE-010). An answer that
/// arrives after either never writes state.
library;

import 'package:dio/dio.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../../core/errors/app_error.dart';
import '../../../core/network/api_client.dart';
import '../../../shared/models/view_state.dart';
import '../data/articles_remote_data_source.dart';
import '../data/remote_article_repository.dart';
import '../domain/article_repository.dart';
import 'articles_list.dart';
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

typedef ArticlesState = ViewState<ArticleList>;

final articlesControllerProvider =
    NotifierProvider<ArticlesController, ArticlesState>(ArticlesController.new);

class ArticlesController extends Notifier<ArticlesState> {
  /// Section 30.1's page size, the server's default.
  static const pageSize = 20;

  /// The one request in flight, if any.
  CancelToken? _inFlight;

  /// Starts at [ViewInitial]: nothing has been requested yet, which is not the
  /// same as a request in flight (REQ-FE-003).
  @override
  ArticlesState build() {
    ref.onDispose(() => _inFlight?.cancel());
    return const ViewState.initial();
  }

  /// Loads the first page and maps the outcome onto the union.
  ///
  /// An empty result becomes [ViewEmpty], never `Success([])` — REQ-UIX-009
  /// requires a real empty state, and a success carrying nothing would render
  /// a blank screen instead.
  Future<void> load() async {
    final token = _start();
    state = const ViewState.loading();
    try {
      final first = await ref.read(loadArticlesProvider)(
        pageSize: pageSize,
        cancelToken: token,
      );
      if (!_isCurrent(token)) return;
      state = first.items.isEmpty
          ? const ViewState.empty()
          : ViewState.success(ArticleList.first(first));
    } on ArticleRequestCancelled {
      // Disposed or superseded: there is no one to tell.
    } on AppError catch (error) {
      // Already user-safe (section 34). Nothing else is caught here: an
      // unexpected exception is a defect and must surface, not be swallowed
      // into a friendly message (section 41.5 forbids `except: pass`).
      if (!_isCurrent(token)) return;
      state = ViewState.error(
        message: error.message,
        retryable: error.isRetryable,
      );
    }
  }

  /// Loads the page after the last one and appends it.
  ///
  /// Does nothing unless the list is showing, the server said a later page
  /// exists, and no page is already in flight — so it is safe to call on
  /// every scroll. A failure keeps every loaded Article and offers the inline
  /// retry, which calls this again.
  Future<void> loadNextPage() async {
    final list = switch (state) {
      ViewSuccess(:final data) => data,
      _ => null,
    };
    if (list == null || !list.hasNext || list.next is NextPageLoading) return;
    final token = _start();
    state = ViewState.success(list.copyWith(next: const NextPage.loading()));
    try {
      final later = await ref.read(loadArticlesProvider)(
        page: list.page + 1,
        pageSize: pageSize,
        cancelToken: token,
      );
      if (!_isCurrent(token)) return;
      state = ViewState.success(list.append(later));
    } on ArticleRequestCancelled {
      // Disposed or superseded: there is no one to tell.
    } on AppError catch (error) {
      if (!_isCurrent(token)) return;
      state = ViewState.success(
        list.copyWith(
          next: NextPage.failed(
            // Every loaded row stays: say so (an interim offline wording).
            message: error.messageKeepingContent,
            retryable: error.isRetryable,
          ),
        ),
      );
    }
  }

  /// Cancels whatever is in flight and makes a new request current.
  CancelToken _start() {
    _inFlight?.cancel();
    return _inFlight = CancelToken();
  }

  /// Whether [token]'s answer may still be shown. A newer request cancels it
  /// ([_start]), and so does disposal; Riverpod keeps this instance across a
  /// rebuild, so the token, not the instance, says whether it is stale.
  bool _isCurrent(CancelToken token) => ref.mounted && !token.isCancelled;
}
