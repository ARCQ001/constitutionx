/// Progress and XP entities — section 23, section 24 (REQ-PRG-002 to 006),
/// REQ-CACHE-008; spec v3.4 REQ-XP-010; ADR 0014.
///
/// The server is the authority for every number here: XP totals, streaks and
/// completion come from its answers, never from arithmetic on this device.
/// Local state only ever moves forward ([mergeForward]): a delayed or replayed
/// answer can never undo a completion or lower a score already shown.
library;

import 'package:flutter/foundation.dart';

/// What progress can be recorded on from this app (the API's terms).
enum ProgressContent {
  article('article', 'articles'),
  learnModule('learn_module', 'learn'),
  quiz('quiz', 'quiz');

  const ProgressContent(this.apiTerm, this.module);

  /// `content_type` on the wire.
  final String apiTerm;

  /// The section 4 module that serves it (`module` on the wire).
  final String module;

  static ProgressContent? fromApi(String term) =>
      values.where((c) => c.apiTerm == term).firstOrNull;
}

/// What a client may report (REQ-PRG-004). Quiz progress is only ever the
/// server's grading of an attempt, never reported.
enum ProgressEventType {
  started('started'),
  completed('completed');

  const ProgressEventType(this.apiTerm);

  final String apiTerm;

  static ProgressEventType? fromApi(String term) =>
      values.where((e) => e.apiTerm == term).firstOrNull;
}

/// `progress_item.status`, in the order progress only moves.
enum ProgressStatus {
  notStarted('not_started'),
  inProgress('in_progress'),
  completed('completed');

  const ProgressStatus(this.apiTerm);

  final String apiTerm;

  static ProgressStatus? fromApi(String term) =>
      values.where((s) => s.apiTerm == term).firstOrNull;

  bool isAtLeast(ProgressStatus other) => index >= other.index;
}

/// Identifies one item of content.
@immutable
class ContentKey {
  const ContentKey(this.content, this.id);

  final ProgressContent content;
  final String id;

  @override
  bool operator ==(Object other) =>
      other is ContentKey && other.content == content && other.id == id;

  @override
  int get hashCode => Object.hash(content, id);

  @override
  String toString() => 'ContentKey(${content.apiTerm})';
}

/// The server's record of one item (GET /progress, or an event's result).
@immutable
class ProgressItem {
  const ProgressItem({
    required this.key,
    required this.status,
    this.score,
    this.completedAt,
    this.updatedAt,
  });

  final ContentKey key;
  final ProgressStatus status;

  /// A quiz's best score, as a percentage; null for reading.
  final double? score;
  final DateTime? completedAt;
  final DateTime? updatedAt;

  @override
  bool operator ==(Object other) =>
      other is ProgressItem &&
      other.key == key &&
      other.status == status &&
      other.score == score &&
      other.completedAt == completedAt &&
      other.updatedAt == updatedAt;

  @override
  int get hashCode => Object.hash(key, status, score, completedAt, updatedAt);
}

/// [incoming] folded into [current] without ever moving backwards
/// (REQ-CACHE-008): the further status, the higher score, the first
/// completion, the latest update.
ProgressItem mergeForward(ProgressItem? current, ProgressItem incoming) {
  if (current == null) return incoming;
  final scores = [?current.score, ?incoming.score];
  final completions = [?current.completedAt, ?incoming.completedAt];
  final updates = [?current.updatedAt, ?incoming.updatedAt];
  return ProgressItem(
    key: incoming.key,
    status: incoming.status.isAtLeast(current.status)
        ? incoming.status
        : current.status,
    score: scores.isEmpty ? null : scores.reduce((a, b) => a > b ? a : b),
    completedAt: completions.isEmpty
        ? null
        : completions.reduce((a, b) => a.isBefore(b) ? a : b),
    updatedAt: updates.isEmpty
        ? null
        : updates.reduce((a, b) => a.isAfter(b) ? a : b),
  );
}

/// The caller's XP and streak, as the server reports them today.
@immutable
class GamificationSummary {
  const GamificationSummary({
    required this.xpTotal,
    required this.streakDays,
    this.lastActivityDate,
  });

  final int xpTotal;
  final int streakDays;
  final DateTime? lastActivityDate;

  @override
  bool operator ==(Object other) =>
      other is GamificationSummary &&
      other.xpTotal == xpTotal &&
      other.streakDays == streakDays &&
      other.lastActivityDate == lastActivityDate;

  @override
  int get hashCode => Object.hash(xpTotal, streakDays, lastActivityDate);
}

/// What one event did, as the server answered it.
@immutable
class ProgressEventResult {
  const ProgressEventResult({
    required this.item,
    required this.xpAwarded,
    required this.replayed,
  });

  final ProgressItem item;

  /// The XP that event's original request earned. For a replay it was already
  /// counted: it is never added to anything shown (ADR 0014, D1).
  final int xpAwarded;

  /// The server answered from its durable record of an earlier send.
  final bool replayed;
}

/// One page of the caller's progress.
@immutable
class ProgressPage {
  const ProgressPage({
    required this.items,
    required this.page,
    required this.hasNext,
  });

  final List<ProgressItem> items;
  final int page;
  final bool hasNext;
}
