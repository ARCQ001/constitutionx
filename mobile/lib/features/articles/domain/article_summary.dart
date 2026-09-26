/// Article list entity — section 10.2, section 9.4 (REQ-API-008).
///
/// The list projection of the `article` row. REQ-API-008 keeps heavy fields
/// (`official_text`, `key_points`) out of list responses; they belong to the
/// detail endpoint, so they are absent here by design rather than by oversight.
///
/// This is a **domain entity**, not an API DTO. No wire shape is assumed: the
/// endpoint that serves Articles arrives in Phase 5, and it maps the section 9.2
/// envelope onto this type then.
library;

import 'package:freezed_annotation/freezed_annotation.dart';

part 'article_summary.freezed.dart';

/// Where a piece of content sits in the review lifecycle — section 12
/// (REQ-CNT-002). Only `verified` content is served as authoritative
/// (REQ-CNT-003).
///
/// REQ-UIX-002 forbids rendering a raw enum string like `in_review`, so the
/// human label lives on the enum and the UI never prints `name`.
enum VerificationStatus {
  draft('Draft'),
  inReview('In review'),
  verified('Verified source'),
  rejected('Rejected'),
  superseded('Superseded'),
  retired('Retired');

  const VerificationStatus(this.label);

  /// The text a reader sees.
  final String label;

  /// Whether this content may be presented as authoritative — REQ-CNT-003.
  bool get isAuthoritative => this == VerificationStatus.verified;
}

@freezed
abstract class ArticleSummary with _$ArticleSummary {
  const factory ArticleSummary({
    /// Internal identifier. Never rendered (REQ-UIX-002).
    required String id,

    /// The Article number as it appears in the Constitution, e.g. "21".
    required String number,
    required String title,
    required VerificationStatus verificationStatus,
    String? part,
  }) = _ArticleSummary;

  const ArticleSummary._();

  /// How the Article is referred to in prose, e.g. "Article 21".
  String get displayReference => 'Article $number';
}
