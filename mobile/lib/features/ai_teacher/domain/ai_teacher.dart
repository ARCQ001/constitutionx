/// AI Teacher entities — section 15, section 16.3 (spec v3.5), REQ-CIT-004, REQ-PLAY-020.
///
/// Every answer the app can show carries its sources: authoritative citations and, kept
/// apart, citations of the learner's own documents, which are never law. Statuses, sources
/// and outcomes are the server's; the app never builds a citation.
library;

import 'package:flutter/foundation.dart';

import '../../../shared/models/citation.dart';

enum AiOutcome {
  answered,
  insufficientEvidence,
  clarification,
  failed;

  static AiOutcome? fromApi(String value) => switch (value) {
    'answered' => answered,
    'insufficient_evidence' => insufficientEvidence,
    'clarification' => clarification,
    'failed' => failed,
    _ => null,
  };
}

@immutable
class DocumentCitation {
  const DocumentCitation({
    required this.documentId,
    required this.filename,
    required this.pageFrom,
    required this.pageTo,
  });

  final String documentId;
  final String filename;
  final int pageFrom;
  final int pageTo;

  String get pages =>
      pageFrom == pageTo ? 'p. $pageFrom' : 'pp. $pageFrom–$pageTo';
}

@immutable
class AiAnswer {
  const AiAnswer({
    required this.text,
    required this.citations,
    required this.documentCitations,
    required this.followUps,
  });

  final String text;
  final List<Citation> citations;
  final List<DocumentCitation> documentCitations;
  final List<String> followUps;
}

@immutable
class AiMessage {
  const AiMessage({
    required this.id,
    required this.fromLearner,
    required this.content,
    required this.outcome,
    required this.answer,
    required this.notice,
    this.unavailableDocumentIds = const {},
    this.unavailableNote,
    this.pending = false,
  });

  final String id;
  final bool fromLearner;
  final String content;
  final AiOutcome? outcome;
  final AiAnswer? answer;

  /// REQ-PLAY-020, worded by the server; null on the learner's own messages.
  final String? notice;

  /// Cited documents since deleted or expired (REQ-AIT-002, spec v3.5): the answer stays,
  /// these sources are shown as no longer available, never as live sources.
  final Set<String> unavailableDocumentIds;

  /// The server's wording for that, when any source is unavailable.
  final String? unavailableNote;

  /// Shown while it is being sent; never stored by the server yet.
  final bool pending;
}

/// A saved conversation in the list (`GET /ai-teacher/threads`).
@immutable
class AiThreadItem {
  const AiThreadItem({
    required this.id,
    required this.title,
    required this.updatedAt,
  });

  final String id;
  final String? title;
  final DateTime updatedAt;
}

@immutable
class AiThread {
  const AiThread({required this.id, required this.messages});

  final String id;
  final List<AiMessage> messages;
}

enum DocumentStatus {
  uploaded,
  processing,
  ready,
  failed;

  static DocumentStatus? fromApi(String value) => switch (value) {
    'uploaded' => uploaded,
    'processing' => processing,
    'ready' => ready,
    'failed' => failed,
    _ => null,
  };

  bool get inProgress => this == uploaded || this == processing;
}

@immutable
class UserDocument {
  const UserDocument({
    required this.id,
    required this.filename,
    required this.status,
    required this.failureReason,
    required this.pageCount,
    required this.scannedPages,
    required this.ocrPages,
    required this.label,
  });

  final String id;
  final String filename;
  final DocumentStatus status;
  final String? failureReason;
  final int? pageCount;
  final int? scannedPages;

  /// Image pages read by the server's local OCR; recognised text may contain errors.
  final int? ocrPages;

  /// "Your document — not verified law", worded by the server.
  final String label;
}
