/// Learn module entities — ADR 0013 ("API contract", A2, A4, P2, P3).
///
/// **Domain entities**, mapped from the Learn responses by the data layer.
/// The server serves only `verified` modules, and through them only served
/// Articles; nothing here adds, reorders or rewrites what it sent.
///
/// [LearnModuleDetail.objective] and [LearnModuleDetail.body] are null until a
/// human authors them and a different human reviews them (ADR 0013, P3). The
/// app shows nothing for a null field and never fills one in. A module's title
/// is the printed sub-heading exactly, brackets included (A2).
///
/// Where a module came from is a [ModuleSource], the same section 12
/// provenance every content detail carries. The reviewer's account is not part
/// of any response and never appears here.
library;

import 'package:freezed_annotation/freezed_annotation.dart';

// The section 12 review states are shared by every content type; Articles
// declared them first (REQ-CNT-002).
import '../../articles/domain/article_summary.dart' show VerificationStatus;

export '../../articles/domain/article_summary.dart' show VerificationStatus;

part 'learn_module.freezed.dart';

/// One module in the list: identifying and governance fields (REQ-API-008).
@freezed
abstract class LearnModuleSummary with _$LearnModuleSummary {
  const factory LearnModuleSummary({
    /// Internal identifier. Never rendered (REQ-UIX-002).
    required String id,

    /// The printed sub-heading, exactly as served (A2).
    required String title,

    /// How many linked, served Articles the module has.
    required int articleCount,
    required VerificationStatus verificationStatus,
    String? topic,

    /// The module's place in printed order, 1-based (A4).
    int? orderIndex,
  }) = _LearnModuleSummary;

  const LearnModuleSummary._();

  /// "Module 2", or null when the server gave no position.
  String? get displayPosition =>
      orderIndex == null ? null : 'Module $orderIndex';
}

/// One page of modules (section 9.4): [hasNext] is the server's own
/// `meta.has_next`, never inferred from counting items.
@freezed
abstract class LearnModulePage with _$LearnModulePage {
  const factory LearnModulePage({
    required List<LearnModuleSummary> items,

    /// 1-based, as the request asked for it.
    required int page,
    required int pageSize,
    required int total,
    required bool hasNext,
  }) = _LearnModulePage;
}

/// One module with its provenance and linked Articles.
@freezed
abstract class LearnModuleDetail with _$LearnModuleDetail {
  const factory LearnModuleDetail({
    /// Internal identifier. Never rendered (REQ-UIX-002).
    required String id,
    required String title,
    required VerificationStatus verificationStatus,
    required DateTime createdAt,
    required DateTime updatedAt,
    required ModuleSource source,

    /// In the Articles list order the server gave (P2).
    required List<LinkedArticle> articles,
    String? topic,
    int? orderIndex,

    /// Authored teaching text: null until written and reviewed (P3).
    String? objective,
    String? body,
    DateTime? reviewedAt,
  }) = _LearnModuleDetail;

  const LearnModuleDetail._();

  /// "Module 7", or null when the server gave no position.
  String? get displayPosition =>
      orderIndex == null ? null : 'Module $orderIndex';
}

/// A linked, served Article: the identifying fields only. Its text is on the
/// Article's own detail.
@freezed
abstract class LinkedArticle with _$LinkedArticle {
  const factory LinkedArticle({
    /// Internal identifier. Never rendered (REQ-UIX-002).
    required String id,
    required String number,
    required String title,
    String? part,
    String? chapter,
  }) = _LinkedArticle;

  const LinkedArticle._();

  /// How the Article is referred to in prose, e.g. "Article 31A".
  String get displayReference => 'Article $number';
}

/// The `content_source` a module was taken from (section 12).
@freezed
abstract class ModuleSource with _$ModuleSource {
  const factory ModuleSource({
    required String id,
    required String authority,
    required String document,
    required String version,
    String? sourceType,
    DateTime? effectiveDate,
  }) = _ModuleSource;
}
