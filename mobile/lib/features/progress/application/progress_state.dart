/// What the progress screens show — REQ-FE-003; section 24, section 31.
///
/// [summary] and [items] follow the REQ-FE-003 union. [confirmed] is what the
/// server holds; [queued] is this device's queue for the signed-in user, kept
/// separate so a screen never presents queued work as confirmed.
library;

import 'package:flutter/foundation.dart';

import '../../../core/errors/app_error.dart';
import '../../../shared/models/view_state.dart';
import '../data/progress_queue_store.dart';
import '../domain/progress.dart';

/// XP a newly confirmed event earned. [sequence] grows with each award, so a
/// screen announces each one once.
@immutable
class Award {
  const Award(this.xp, this.sequence);

  const Award.none() : xp = 0, sequence = 0;

  final int xp;
  final int sequence;
}

/// One item as a screen shows it.
@immutable
class ItemProgress {
  const ItemProgress({
    required this.confirmed,
    required this.queued,
    required this.failed,
  });

  /// What the server holds; null when it holds nothing or is not yet known.
  final ProgressStatus? confirmed;

  /// The furthest event waiting on this device, if any.
  final ProgressEventType? queued;

  /// An event for this item could not be saved and is waiting for the user.
  final bool failed;

  bool get isConfirmedComplete => confirmed == ProgressStatus.completed;
}

@immutable
class ProgressState {
  const ProgressState({
    this.summary = const ViewState.initial(),
    this.items = const ViewState.initial(),
    this.confirmed = const {},
    this.queued = const [],
    this.syncProblem,
    this.award = const Award.none(),
  });

  final ViewState<GamificationSummary> summary;

  /// Whether the server's items have loaded (the count when they have).
  final ViewState<int> items;
  final Map<ContentKey, ProgressItem> confirmed;
  final List<QueuedEvent> queued;

  /// Why the last drain stopped early (offline, rate limited…), if it did.
  final AppError? syncProblem;
  final Award award;

  /// Events waiting to be sent.
  List<QueuedEvent> get waiting => [
    for (final event in queued)
      if (!event.isFailed) event,
  ];

  /// Events that could not be saved and wait for the user.
  List<QueuedEvent> get failed => [
    for (final event in queued)
      if (event.isFailed) event,
  ];

  ItemProgress itemOf(ContentKey key) {
    ProgressEventType? queuedType;
    var failed = false;
    for (final event in queued) {
      if (event.key != key) continue;
      if (event.isFailed) {
        failed = true;
      } else if (queuedType != ProgressEventType.completed) {
        queuedType = event.eventType;
      }
    }
    return ItemProgress(
      confirmed: confirmed[key]?.status,
      queued: queuedType,
      failed: failed,
    );
  }

  /// In-progress items, latest change first.
  List<ProgressItem> get inProgress {
    final items = [
      for (final item in confirmed.values)
        if (item.status == ProgressStatus.inProgress) item,
    ];
    items.sort(
      (a, b) =>
          (b.updatedAt ?? DateTime(0)).compareTo(a.updatedAt ?? DateTime(0)),
    );
    return items;
  }

  ProgressState copyWith({
    ViewState<GamificationSummary>? summary,
    ViewState<int>? items,
    Map<ContentKey, ProgressItem>? confirmed,
    List<QueuedEvent>? queued,
    AppError? syncProblem,
    bool clearSyncProblem = false,
    Award? award,
  }) => ProgressState(
    summary: summary ?? this.summary,
    items: items ?? this.items,
    confirmed: confirmed ?? this.confirmed,
    queued: queued ?? this.queued,
    syncProblem: clearSyncProblem ? null : syncProblem ?? this.syncProblem,
    award: award ?? this.award,
  );
}
