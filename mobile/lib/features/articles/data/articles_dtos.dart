/// The Articles wire contract — section 9.2, section 9.8 (REQ-API-013),
/// section 11 (`KeyPoints`); ADR 0012.
///
/// Decoded strictly: every key the contract defines must be present, with its
/// type, or decoding fails — json_serializable's checked mode reports a wrong
/// type, `required: true` a missing key. Keys the contract does not define are
/// ignored, so an additive server change cannot break a shipped app. Values
/// the contract constrains further are checked when mapped to the domain
/// (`toDomain`), which throws [FormatException] on anything else:
///
/// - `verification_status` must be one of the section 12 states;
/// - timestamps must be UTC ISO-8601 with `Z` at second precision, and
///   `effective_date` a `YYYY-MM-DD` date;
/// - a served Article must have a title — none is ever invented;
/// - a detail's `source_id` must name its `source`.
///
/// `official_text` passes through untouched: no trimming, re-wrapping,
/// quote or spelling correction (ADR 0012, A3; H5).
library;

import 'package:json_annotation/json_annotation.dart';

import '../domain/article_detail.dart';
import '../domain/article_page.dart';
import '../domain/article_summary.dart';

part 'articles_dtos.g.dart';

const _contract = JsonSerializable(
  createToJson: false,
  fieldRename: FieldRename.snake,
  checked: true,
);

final _timestamp = RegExp(r'^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$');
final _date = RegExp(r'^\d{4}-\d{2}-\d{2}$');

DateTime _utc(String value) {
  if (!_timestamp.hasMatch(value)) {
    throw const FormatException('not a UTC second-precision timestamp');
  }
  return DateTime.parse(value);
}

DateTime? _utcOrNull(String? value) => value == null ? null : _utc(value);

DateTime? _dateOrNull(String? value) {
  if (value == null) return null;
  if (!_date.hasMatch(value)) throw const FormatException('not a date');
  final [year, month, day] = value.split('-').map(int.parse).toList();
  return DateTime.utc(year, month, day);
}

VerificationStatus _status(String value) => switch (value) {
  'draft' => VerificationStatus.draft,
  'in_review' => VerificationStatus.inReview,
  'verified' => VerificationStatus.verified,
  'rejected' => VerificationStatus.rejected,
  'superseded' => VerificationStatus.superseded,
  'retired' => VerificationStatus.retired,
  _ => throw const FormatException('not a verification status'),
};

String _title(String? value) =>
    value ?? (throw const FormatException('a served Article has no title'));

/// `GET /articles` item: identifying and governance fields (REQ-API-008).
@_contract
class ArticleListItemDto {
  const ArticleListItemDto({
    required this.id,
    required this.number,
    required this.part,
    required this.chapter,
    required this.title,
    required this.verificationStatus,
    required this.reviewedAt,
    required this.sourceId,
  });

  factory ArticleListItemDto.fromJson(Map<String, dynamic> json) =>
      _$ArticleListItemDtoFromJson(json);

  @JsonKey(required: true)
  final String id;
  @JsonKey(required: true)
  final String number;
  @JsonKey(required: true)
  final String? part;
  @JsonKey(required: true)
  final String? chapter;
  @JsonKey(required: true)
  final String? title;
  @JsonKey(required: true)
  final String verificationStatus;
  @JsonKey(required: true)
  final String? reviewedAt;
  @JsonKey(required: true)
  final String sourceId;

  ArticleSummary toDomain() {
    _utcOrNull(reviewedAt); // the contract's form, checked even if unused
    return ArticleSummary(
      id: id,
      number: number,
      title: _title(title),
      verificationStatus: _status(verificationStatus),
      part: part,
    );
  }
}

/// The section 9.4 page `meta`.
@_contract
class PageMetaDto {
  const PageMetaDto({
    required this.page,
    required this.pageSize,
    required this.total,
    required this.hasNext,
  });

  factory PageMetaDto.fromJson(Map<String, dynamic> json) =>
      _$PageMetaDtoFromJson(json);

  @JsonKey(required: true)
  final int page;
  @JsonKey(required: true)
  final int pageSize;
  @JsonKey(required: true)
  final int total;
  @JsonKey(required: true)
  final bool hasNext;
}

/// The `GET /articles` envelope: `{"data": [...], "meta": {...}}`.
@_contract
class ArticlesPageDto {
  const ArticlesPageDto({required this.data, required this.meta});

  factory ArticlesPageDto.fromJson(Map<String, dynamic> json) =>
      _$ArticlesPageDtoFromJson(json);

  @JsonKey(required: true)
  final List<ArticleListItemDto> data;
  @JsonKey(required: true)
  final PageMetaDto meta;

  ArticlePage toDomain() => ArticlePage(
    items: [for (final item in data) item.toDomain()],
    page: meta.page,
    pageSize: meta.pageSize,
    total: meta.total,
    hasNext: meta.hasNext,
  );
}

/// The detail's `source` (section 12 provenance).
@_contract
class ArticleSourceDto {
  const ArticleSourceDto({
    required this.id,
    required this.authority,
    required this.document,
    required this.sourceType,
    required this.version,
    required this.effectiveDate,
  });

  factory ArticleSourceDto.fromJson(Map<String, dynamic> json) =>
      _$ArticleSourceDtoFromJson(json);

  @JsonKey(required: true)
  final String id;
  @JsonKey(required: true)
  final String authority;
  @JsonKey(required: true)
  final String document;
  @JsonKey(required: true)
  final String? sourceType;
  @JsonKey(required: true)
  final String version;
  @JsonKey(required: true)
  final String? effectiveDate;

  ArticleSource toDomain() => ArticleSource(
    id: id,
    authority: authority,
    document: document,
    version: version,
    sourceType: sourceType,
    effectiveDate: _dateOrNull(effectiveDate),
  );
}

/// One `KeyPoints` entry (section 11).
@_contract
class KeyPointDto {
  const KeyPointDto({required this.text, required this.citationChunkId});

  factory KeyPointDto.fromJson(Map<String, dynamic> json) =>
      _$KeyPointDtoFromJson(json);

  @JsonKey(required: true)
  final String text;
  @JsonKey(required: true)
  final String? citationChunkId;
}

/// `article.key_points` (section 11): `{"points": [...]}`.
@_contract
class KeyPointsDto {
  const KeyPointsDto({required this.points});

  factory KeyPointsDto.fromJson(Map<String, dynamic> json) =>
      _$KeyPointsDtoFromJson(json);

  @JsonKey(required: true)
  final List<KeyPointDto> points;
}

/// `GET /articles/{id}`: every section 10 field but `reviewer_id`, and the
/// source.
@_contract
class ArticleDetailDto {
  const ArticleDetailDto({
    required this.id,
    required this.number,
    required this.part,
    required this.chapter,
    required this.title,
    required this.verificationStatus,
    required this.reviewedAt,
    required this.sourceId,
    required this.officialText,
    required this.simplifiedExplanation,
    required this.keyPoints,
    required this.supersedesId,
    required this.supersededById,
    required this.createdAt,
    required this.updatedAt,
    required this.source,
  });

  factory ArticleDetailDto.fromJson(Map<String, dynamic> json) =>
      _$ArticleDetailDtoFromJson(json);

  @JsonKey(required: true)
  final String id;
  @JsonKey(required: true)
  final String number;
  @JsonKey(required: true)
  final String? part;
  @JsonKey(required: true)
  final String? chapter;
  @JsonKey(required: true)
  final String? title;
  @JsonKey(required: true)
  final String verificationStatus;
  @JsonKey(required: true)
  final String? reviewedAt;
  @JsonKey(required: true)
  final String sourceId;
  @JsonKey(required: true)
  final String? officialText;
  @JsonKey(required: true)
  final String? simplifiedExplanation;
  @JsonKey(required: true)
  final KeyPointsDto? keyPoints;
  @JsonKey(required: true)
  final String? supersedesId;
  @JsonKey(required: true)
  final String? supersededById;
  @JsonKey(required: true)
  final String createdAt;
  @JsonKey(required: true)
  final String updatedAt;
  @JsonKey(required: true)
  final ArticleSourceDto source;

  ArticleDetail toDomain() {
    if (sourceId != source.id) {
      throw const FormatException('source_id does not name the source');
    }
    return ArticleDetail(
      id: id,
      number: number,
      title: _title(title),
      verificationStatus: _status(verificationStatus),
      createdAt: _utc(createdAt),
      updatedAt: _utc(updatedAt),
      source: source.toDomain(),
      part: part,
      chapter: chapter,
      reviewedAt: _utcOrNull(reviewedAt),
      officialText: officialText,
      simplifiedExplanation: simplifiedExplanation,
      keyPoints: keyPoints == null
          ? null
          : [
              for (final point in keyPoints!.points)
                ArticleKeyPoint(
                  text: point.text,
                  citationChunkId: point.citationChunkId,
                ),
            ],
      supersedesId: supersedesId,
      supersededById: supersededById,
    );
  }
}

/// The `GET /articles/{id}` envelope: `{"data": {...}, "meta": {}}`.
@_contract
class ArticleDetailEnvelopeDto {
  const ArticleDetailEnvelopeDto({required this.data});

  factory ArticleDetailEnvelopeDto.fromJson(Map<String, dynamic> json) =>
      _$ArticleDetailEnvelopeDtoFromJson(json);

  @JsonKey(required: true)
  final ArticleDetailDto data;
}
