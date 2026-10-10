/// The loaded Articles list and its paging — REQ-FE-003, REQ-PERF-003; ADR
/// 0012 (D-M1, mobile contract).
///
/// [ArticleList] is what `ViewState.success` carries for the Articles screen.
/// Paging lives inside it, as [NextPage], so the REQ-FE-003 union itself is
/// unchanged: whether a later page exists comes only from the server's
/// `has_next`, and fetching it is idle, in flight, or failed with an inline
/// retry, while every Article already loaded stays on screen.
library;

import 'package:freezed_annotation/freezed_annotation.dart';

import '../domain/article_page.dart';
import '../domain/article_summary.dart';

part 'articles_list.freezed.dart';

@freezed
abstract class ArticleList with _$ArticleList {
  const factory ArticleList({
    required List<ArticleSummary> items,

    /// The last page loaded, 1-based.
    required int page,

    /// Whether a later page holds more — the server says so.
    required bool hasNext,
    @Default(NextPage.idle()) NextPage next,
  }) = _ArticleList;

  const ArticleList._();

  /// The list as its first page leaves it.
  factory ArticleList.first(ArticlePage first) =>
      ArticleList(items: first.items, page: first.page, hasNext: first.hasNext);

  /// This list with [later] appended: the Articles already loaded are kept,
  /// in order and as the same objects, and paging is idle again.
  ArticleList append(ArticlePage later) => ArticleList(
    items: [...items, ...later.items],
    page: later.page,
    hasNext: later.hasNext,
  );
}

/// Fetching the next page.
@freezed
sealed class NextPage with _$NextPage {
  /// Nothing in flight.
  const factory NextPage.idle() = NextPageIdle;

  /// The next page is in flight; another request waits for it to end.
  const factory NextPage.loading() = NextPageLoading;

  /// The next page failed. [message] is already user-safe (section 34);
  /// [retryable] decides the inline action (REQ-ERR-003; ADR 0007, D13).
  const factory NextPage.failed({
    required String message,
    required bool retryable,
  }) = NextPageFailed;
}
