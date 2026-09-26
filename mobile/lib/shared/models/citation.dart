/// The Citation object — section 16.1 (REQ-CIT-001).
///
/// Mirrors the backend contract field for field. Section 11 requires the Dart
/// side to carry the matching Freezed model for every JSONB shape, and
/// `decision_outcome.citations` is a `CitationList` of exactly this object.
///
/// Phase 1 builds the model and its presentation (`AppCitationList`). Nothing
/// produces citations yet — AI Teacher is Phase 12 — so there is no JSON
/// serialization here: the wire format arrives with the API that serves it.
///
/// REQ-CIT-004: an AI answer without visible sources MUST NOT render. That is
/// why this model and its component exist before the feature that fills them.
library;

import 'package:freezed_annotation/freezed_annotation.dart';

part 'citation.freezed.dart';

@freezed
abstract class Citation with _$Citation {
  const factory Citation({
    /// Identifiers. Held for correlation and never rendered: REQ-UIX-002
    /// forbids showing a UUID to a user.
    required String citationId,
    required String chunkId,
    required String sourceId,

    /// Provenance, and the part a reader actually sees.
    required String document,
    required String authority,
    required String version,
    String? article,
    String? part,
    String? clause,
    int? page,

    /// Set when the claim came from a video transcript, so the citation can
    /// point at the moment it was said (REQ-VID-007, REQ-CIT-002 step 7).
    String? mediaId,
    double? startSeconds,
    DateTime? effectiveDate,
  }) = _Citation;

  const Citation._();

  /// Whether this citation points into a video rather than a text source.
  bool get isFromMedia => mediaId != null;
}
