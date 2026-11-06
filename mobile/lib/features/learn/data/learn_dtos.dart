/// The Learn wire contract — section 9.2, section 9.4; ADR 0013 ("API
/// contract", A6).
///
/// Decoded strictly, as the Articles contract is: every key the contract
/// defines must be present, with its type, or decoding fails — json_serializable's
/// checked mode reports a wrong type, `required: true` a missing key. Keys the
/// contract does not define are ignored, so an additive server change cannot
/// break a shipped app. Values the contract constrains further are checked when
/// mapped to the domain (`toDomain`), which throws [FormatException] on
/// anything else:
///
/// - `verification_status` must be one of the section 12 states;
/// - timestamps must be UTC ISO-8601 with `Z` at second precision, and
///   `effective_date` a `YYYY-MM-DD` date;
/// - a served module and a linked Article must each have a title — none is
///   ever invented;
/// - `article_count` cannot be negative;
/// - a detail's `source_id` must name its `source`.
///
/// `objective` and `body` pass through untouched, null included (ADR 0013, P3).
library;

import 'package:json_annotation/json_annotation.dart';

import '../domain/learn_module.dart';

part 'learn_dtos.g.dart';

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
    value ?? (throw const FormatException('a served item has no title'));

/// `GET /learn/modules` item: identifying and governance fields.
@_contract
class LearnModuleListItemDto {
  const LearnModuleListItemDto({
    required this.id,
    required this.title,
    required this.topic,
    required this.orderIndex,
    required this.articleCount,
    required this.verificationStatus,
    required this.reviewedAt,
    required this.sourceId,
  });

  factory LearnModuleListItemDto.fromJson(Map<String, dynamic> json) =>
      _$LearnModuleListItemDtoFromJson(json);

  @JsonKey(required: true)
  final String id;
  @JsonKey(required: true)
  final String? title;
  @JsonKey(required: true)
  final String? topic;
  @JsonKey(required: true)
  final int? orderIndex;
  @JsonKey(required: true)
  final int articleCount;
  @JsonKey(required: true)
  final String verificationStatus;
  @JsonKey(required: true)
  final String? reviewedAt;
  @JsonKey(required: true)
  final String sourceId;

  LearnModuleSummary toDomain() {
    _utcOrNull(reviewedAt); // the contract's form, checked even if unused
    if (articleCount < 0) {
      throw const FormatException('a negative article_count');
    }
    return LearnModuleSummary(
      id: id,
      title: _title(title),
      articleCount: articleCount,
      verificationStatus: _status(verificationStatus),
      topic: topic,
      orderIndex: orderIndex,
    );
  }
}

/// The section 9.4 page `meta`.
@_contract
class LearnPageMetaDto {
  const LearnPageMetaDto({
    required this.page,
    required this.pageSize,
    required this.total,
    required this.hasNext,
  });

  factory LearnPageMetaDto.fromJson(Map<String, dynamic> json) =>
      _$LearnPageMetaDtoFromJson(json);

  @JsonKey(required: true)
  final int page;
  @JsonKey(required: true)
  final int pageSize;
  @JsonKey(required: true)
  final int total;
  @JsonKey(required: true)
  final bool hasNext;
}

/// The `GET /learn/modules` envelope: `{"data": [...], "meta": {...}}`.
@_contract
class LearnModulesPageDto {
  const LearnModulesPageDto({required this.data, required this.meta});

  factory LearnModulesPageDto.fromJson(Map<String, dynamic> json) =>
      _$LearnModulesPageDtoFromJson(json);

  @JsonKey(required: true)
  final List<LearnModuleListItemDto> data;
  @JsonKey(required: true)
  final LearnPageMetaDto meta;

  LearnModulePage toDomain() => LearnModulePage(
    items: [for (final item in data) item.toDomain()],
    page: meta.page,
    pageSize: meta.pageSize,
    total: meta.total,
    hasNext: meta.hasNext,
  );
}

/// The detail's `source` (section 12 provenance).
@_contract
class LearnSourceDto {
  const LearnSourceDto({
    required this.id,
    required this.authority,
    required this.document,
    required this.sourceType,
    required this.version,
    required this.effectiveDate,
  });

  factory LearnSourceDto.fromJson(Map<String, dynamic> json) =>
      _$LearnSourceDtoFromJson(json);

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

  ModuleSource toDomain() => ModuleSource(
    id: id,
    authority: authority,
    document: document,
    version: version,
    sourceType: sourceType,
    effectiveDate: _dateOrNull(effectiveDate),
  );
}

/// A linked Article: the Articles list's identifying fields only.
@_contract
class LinkedArticleDto {
  const LinkedArticleDto({
    required this.id,
    required this.number,
    required this.part,
    required this.chapter,
    required this.title,
  });

  factory LinkedArticleDto.fromJson(Map<String, dynamic> json) =>
      _$LinkedArticleDtoFromJson(json);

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

  LinkedArticle toDomain() => LinkedArticle(
    id: id,
    number: number,
    title: _title(title),
    part: part,
    chapter: chapter,
  );
}

/// `GET /learn/modules/{id}`: every section 10 field but `reviewer_id`, the
/// source and the linked, served Articles.
@_contract
class LearnModuleDetailDto {
  const LearnModuleDetailDto({
    required this.id,
    required this.title,
    required this.topic,
    required this.orderIndex,
    required this.objective,
    required this.body,
    required this.verificationStatus,
    required this.reviewedAt,
    required this.sourceId,
    required this.createdAt,
    required this.updatedAt,
    required this.source,
    required this.articles,
  });

  factory LearnModuleDetailDto.fromJson(Map<String, dynamic> json) =>
      _$LearnModuleDetailDtoFromJson(json);

  @JsonKey(required: true)
  final String id;
  @JsonKey(required: true)
  final String? title;
  @JsonKey(required: true)
  final String? topic;
  @JsonKey(required: true)
  final int? orderIndex;
  @JsonKey(required: true)
  final String? objective;
  @JsonKey(required: true)
  final String? body;
  @JsonKey(required: true)
  final String verificationStatus;
  @JsonKey(required: true)
  final String? reviewedAt;
  @JsonKey(required: true)
  final String sourceId;
  @JsonKey(required: true)
  final String createdAt;
  @JsonKey(required: true)
  final String updatedAt;
  @JsonKey(required: true)
  final LearnSourceDto source;
  @JsonKey(required: true)
  final List<LinkedArticleDto> articles;

  LearnModuleDetail toDomain() {
    if (sourceId != source.id) {
      throw const FormatException('source_id does not name the source');
    }
    return LearnModuleDetail(
      id: id,
      title: _title(title),
      verificationStatus: _status(verificationStatus),
      createdAt: _utc(createdAt),
      updatedAt: _utc(updatedAt),
      source: source.toDomain(),
      articles: [for (final article in articles) article.toDomain()],
      topic: topic,
      orderIndex: orderIndex,
      objective: objective,
      body: body,
      reviewedAt: _utcOrNull(reviewedAt),
    );
  }
}

/// The `GET /learn/modules/{id}` envelope: `{"data": {...}, "meta": {}}`.
@_contract
class LearnModuleDetailEnvelopeDto {
  const LearnModuleDetailEnvelopeDto({required this.data});

  factory LearnModuleDetailEnvelopeDto.fromJson(Map<String, dynamic> json) =>
      _$LearnModuleDetailEnvelopeDtoFromJson(json);

  @JsonKey(required: true)
  final LearnModuleDetailDto data;
}
