/// One page of Articles — section 9.4 (REQ-API-006, REQ-API-007), section 9.8.
///
/// The items of the page asked for, and the server's own account of where it
/// sits: [hasNext] comes from the response's `meta.has_next`, never from
/// counting items (ADR 0012, D-M1).
library;

import 'package:freezed_annotation/freezed_annotation.dart';

import 'article_summary.dart';

part 'article_page.freezed.dart';

@freezed
abstract class ArticlePage with _$ArticlePage {
  const factory ArticlePage({
    required List<ArticleSummary> items,

    /// 1-based, as the request asked for it.
    required int page,
    required int pageSize,

    /// Every served Article the request could reach, across all pages.
    required int total,

    /// Whether a later page holds more — the server says so.
    required bool hasNext,
  }) = _ArticlePage;
}
