/// One Article with its provenance — section 9.8 (REQ-API-013), section 12.
///
/// A **domain entity**, mapped from the detail response by the data layer.
/// [officialText] is the constitutional text exactly as the server sent it,
/// in the REQ-CNT-010 form: nothing here trims, re-wraps, corrects or
/// otherwise normalises it (ADR 0012, A3; H5).
///
/// [source] is where the text was taken from (section 12). The reviewer's
/// account is not part of the response and never appears here.
library;

import 'package:freezed_annotation/freezed_annotation.dart';

import 'article_summary.dart';

part 'article_detail.freezed.dart';

@freezed
abstract class ArticleDetail with _$ArticleDetail {
  const factory ArticleDetail({
    /// Internal identifier. Never rendered (REQ-UIX-002).
    required String id,
    required String number,
    required String title,
    required VerificationStatus verificationStatus,
    required DateTime createdAt,
    required DateTime updatedAt,
    required ArticleSource source,
    String? part,
    String? chapter,
    DateTime? reviewedAt,
    String? officialText,
    String? simplifiedExplanation,
    List<ArticleKeyPoint>? keyPoints,
    String? supersedesId,
    String? supersededById,
  }) = _ArticleDetail;

  const ArticleDetail._();

  /// How the Article is referred to in prose, e.g. "Article 21A".
  String get displayReference => 'Article $number';
}

/// The `content_source` an Article was taken from (section 12).
@freezed
abstract class ArticleSource with _$ArticleSource {
  const factory ArticleSource({
    required String id,
    required String authority,
    required String document,
    required String version,
    String? sourceType,
    DateTime? effectiveDate,
  }) = _ArticleSource;
}

/// One entry of `article.key_points` (section 11, `KeyPoints`).
@freezed
abstract class ArticleKeyPoint with _$ArticleKeyPoint {
  const factory ArticleKeyPoint({
    required String text,
    String? citationChunkId,
  }) = _ArticleKeyPoint;
}
