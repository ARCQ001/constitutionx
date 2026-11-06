/// Progress, XP and the event queue, for the screens — REQ-FE-001, REQ-FE-003;
/// section 23, section 24, section 31; ADR 0014.
///
/// The `Notifier` layer. It keeps apart what the server has confirmed and what
/// is only queued on this device:
///
/// - the XP summary is always the server's, re-read after events are
///   confirmed; nothing here adds XP up, so a replayed answer can never count
///   twice, and a stale answer can never replace a newer total (the latest
///   request wins);
/// - confirmed items come from `GET /progress` and from event answers, merged
///   forward only (REQ-CACHE-008);
/// - queued and failed events come from the local queue, for the current
///   owner only.
///
/// Recording an event queues it durably first, then drains. User-scoped: it is
/// reset whenever a session ends (REQ-CACHE-010).
library;

import 'dart:async';

import 'package:dio/dio.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../../core/cache/database_provider.dart';
import '../../../core/cache/owner_changed.dart';
import '../../../core/errors/app_error.dart';
import '../../../core/network/api_client.dart';
import '../../../core/security/session_owner.dart';
import '../../../shared/models/view_state.dart';
import '../data/progress_queue_store.dart';
import '../data/remote_progress_repository.dart';
import '../domain/progress.dart';
import '../domain/progress_repository.dart';
import 'progress_state.dart';
import 'progress_sync.dart';

final progressRepositoryProvider = Provider<ProgressRepository>(
  (ref) => RemoteProgressRepository(ref.watch(apiClientProvider)),
);

final progressQueueStoreProvider = Provider<ProgressQueueStore>(
  (ref) => ProgressQueueStore(ref.watch(appDatabaseProvider)),
);

final progressSyncProvider = Provider<ProgressSync>((ref) {
  final sync = ProgressSync(
    store: ref.watch(progressQueueStoreProvider),
    repository: ref.watch(progressRepositoryProvider),
    owner: ref.watch(sessionOwnerProvider),
    clock: ref.watch(localClockProvider),
  );
  ref.onDispose(sync.close);
  return sync;
});

final progressControllerProvider =
    NotifierProvider<ProgressController, ProgressState>(ProgressController.new);

class ProgressController extends Notifier<ProgressState> {
  /// At most this many pages of 100 items are read: every item served today
  /// fits in the first.
  static const maxPages = 10;
  static const pageSize = 100;

  final _cancel = CancelToken();
  StreamSubscription<List<QueuedEvent>>? _queue;
  StreamSubscription<DrainReport>? _reports;
  Timer? _wake;
  int _summaryRequest = 0;

  String? get _owner => ref.read(sessionOwnerProvider)();

  @override
  ProgressState build() {
    ref.onDispose(() {
      _cancel.cancel();
      _queue?.cancel();
      _reports?.cancel();
      _wake?.cancel();
    });
    final owner = _owner;
    if (owner != null) {
      _queue = ref
          .read(progressQueueStoreProvider)
          .watch(owner)
          .listen((events) => state = state.copyWith(queued: events));
      _reports = ref.read(progressSyncProvider).reports.listen(_apply);
    }
    return const ProgressState();
  }

  /// Reads the server's summary and items, then drains the queue.
  Future<void> load() async {
    state = state.copyWith(
      summary: const ViewState.loading(),
      items: const ViewState.loading(),
    );
    await Future.wait([refreshSummary(), _loadItems()]);
    unawaited(sync());
  }

  /// Re-reads the XP summary. Only the latest request's answer is kept.
  Future<void> refreshSummary() async {
    final request = ++_summaryRequest;
    try {
      final summary = await ref
          .read(progressRepositoryProvider)
          .fetchSummary(cancelToken: _cancel);
      if (!ref.mounted || request != _summaryRequest) return;
      state = state.copyWith(summary: ViewState.success(summary));
    } on ProgressRequestCancelled {
      // Disposed: nobody is waiting.
    } on AppError catch (error) {
      if (!ref.mounted || request != _summaryRequest) return;
      // A summary already shown stays; it is the last one the server gave.
      if (state.summary is ViewSuccess<GamificationSummary>) return;
      state = state.copyWith(
        summary: ViewState.error(
          message: error.message,
          retryable: error.isRetryable,
        ),
      );
    }
  }

  Future<void> _loadItems() async {
    try {
      final items = <ContentKey, ProgressItem>{};
      for (var page = 1; page <= maxPages; page++) {
        final result = await ref
            .read(progressRepositoryProvider)
            .fetchProgress(
              page: page,
              pageSize: pageSize,
              cancelToken: _cancel,
            );
        for (final item in result.items) {
          items[item.key] = mergeForward(items[item.key], item);
        }
        if (!result.hasNext) break;
      }
      if (!ref.mounted) return;
      // Answers already confirmed by events since the request began stay.
      final merged = {...items};
      for (final MapEntry(:key, :value) in state.confirmed.entries) {
        merged[key] = mergeForward(merged[key], value);
      }
      state = state.copyWith(
        confirmed: merged,
        items: ViewState.success(merged.length),
      );
    } on ProgressRequestCancelled {
      // Disposed.
    } on AppError catch (error) {
      if (!ref.mounted) return;
      state = state.copyWith(
        items: ViewState.error(
          message: error.message,
          retryable: error.isRetryable,
        ),
      );
    }
  }

  /// Queues one event durably, then drains. Returns false when there is no
  /// session to own it (nothing is queued).
  Future<bool> record(ContentKey key, ProgressEventType type) async {
    final owner = _owner;
    if (owner == null) return false;
    final currentOwner = ref.read(sessionOwnerProvider);
    try {
      await ref
          .read(progressQueueStoreProvider)
          .enqueue(
            owner: owner,
            key: key,
            type: type,
            now: ref.read(localClockProvider)(),
            isCurrent: () => currentOwner() == owner,
          );
    } on OwnerChanged {
      return false; // signed out meanwhile: nothing is kept for them
    }
    if (ref.mounted) unawaited(sync());
    return true;
  }

  /// Drains the queue. Its results arrive through [_apply], once each.
  Future<void> sync() async {
    if (_owner == null) return; // no session: nothing may be sent
    await ref.read(progressSyncProvider).drain();
  }

  /// Applies one drain round's report: only if it sent for the current user.
  void _apply(DrainReport report) {
    if (!ref.mounted || report.owner == null || report.owner != _owner) {
      return; // signed out or switched meanwhile: not this user's answers
    }
    var confirmed = state.confirmed;
    var earned = 0;
    for (final result in report.results) {
      confirmed = {
        ...confirmed,
        result.item.key: mergeForward(confirmed[result.item.key], result.item),
      };
      if (!result.replayed) earned += result.xpAwarded; // never a replay
    }
    state = state.copyWith(
      confirmed: confirmed,
      syncProblem: report.stoppedBy,
      // A problem stays shown until a drain gets something through.
      clearSyncProblem: report.stoppedBy == null && report.results.isNotEmpty,
      award: earned > 0 ? Award(earned, state.award.sequence + 1) : null,
    );
    if (report.results.isNotEmpty) unawaited(refreshSummary());
    _scheduleWake(report.nextWake);
  }

  /// The owner asked to try every waiting and failed event again now.
  Future<void> retryAll() async {
    final owner = _owner;
    if (owner == null) return;
    await ref.read(progressQueueStoreProvider).retryAll(owner);
    await sync();
  }

  /// The owner chose to discard the events that could not be saved.
  Future<void> discardFailed() async {
    final owner = _owner;
    if (owner == null) return;
    await ref.read(progressQueueStoreProvider).discardFailed(owner);
  }

  void _scheduleWake(DateTime? at) {
    _wake?.cancel();
    if (at == null) return;
    var wait = at.difference(ref.read(localClockProvider)());
    if (wait.isNegative) wait = Duration.zero;
    _wake = Timer(wait, () {
      if (ref.mounted) unawaited(sync());
    });
  }
}
