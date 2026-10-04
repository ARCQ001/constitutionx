/// Article detail screen state — REQ-FE-003, REQ-FE-010; ADR 0012 (mobile
/// contract); ADR 0007.
///
/// The `Notifier` layer for one Article, keyed by its id. It is auto-disposed:
/// once the detail screen closes nothing listens, the controller goes, and
/// its in-flight request is cancelled with it. An answer that arrives after
/// that, or after a newer load, never writes state.
///
/// The state is the REQ-FE-003 union as it is: there is no Empty here — an
/// Article the server does not serve is `notFound`, which no retry can fix.
library;

import 'package:dio/dio.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../../core/errors/app_error.dart';
import '../../../shared/models/view_state.dart';
import '../domain/article_detail.dart';
import '../domain/article_repository.dart';
import 'articles_controller.dart';
import 'load_article.dart';

final loadArticleProvider = Provider<LoadArticle>(
  (ref) => LoadArticle(ref.watch(articleRepositoryProvider)),
);

typedef ArticleDetailState = ViewState<ArticleDetail>;

final articleDetailControllerProvider = NotifierProvider.autoDispose
    .family<ArticleDetailController, ArticleDetailState, String>(
      ArticleDetailController.new,
    );

class ArticleDetailController extends Notifier<ArticleDetailState> {
  ArticleDetailController(this.id);

  /// The Article this controller loads. Never rendered (REQ-UIX-002).
  final String id;

  /// The one request in flight, if any.
  CancelToken? _inFlight;

  /// Starts at [ViewInitial]: nothing requested yet (REQ-FE-003).
  @override
  ArticleDetailState build() {
    ref.onDispose(() => _inFlight?.cancel());
    return const ViewState.initial();
  }

  /// Loads the Article and maps the outcome onto the union. A failure is
  /// already user-safe (section 34); whether it is retryable decides the
  /// screen's action (REQ-ERR-003).
  Future<void> load() async {
    _inFlight?.cancel();
    final token = _inFlight = CancelToken();
    state = const ViewState.loading();
    try {
      final detail = await ref.read(loadArticleProvider)(
        id,
        cancelToken: token,
      );
      if (!_isCurrent(token)) return;
      state = ViewState.success(detail);
    } on ArticleRequestCancelled {
      // Disposed or superseded: there is no one to tell.
    } on AppError catch (error) {
      // Nothing else is caught: an unexpected exception is a defect and must
      // surface (section 41.5).
      if (!_isCurrent(token)) return;
      state = ViewState.error(
        message: error.message,
        retryable: error.isRetryable,
      );
    }
  }

  /// Whether [token]'s answer may still be shown: a newer load and disposal
  /// both cancel it.
  bool _isCurrent(CancelToken token) => ref.mounted && !token.isCancelled;
}
