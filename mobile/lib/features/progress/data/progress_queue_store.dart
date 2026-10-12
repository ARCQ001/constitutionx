/// The durable progress-event queue — section 31 (REQ-CACHE-006, REQ-CACHE-007,
/// REQ-CACHE-010); spec v3.4 REQ-API-014.
///
/// The `LocalDataSource` over the app's Drift database. An event is written in
/// one statement with its key and its exact body, before anything is sent, so
/// a crash at any later moment leaves either nothing or the complete row.
/// Every read and write names the owner: a row is only ever seen, sent or
/// removed for the user who queued it.
library;

import 'package:drift/drift.dart';

import '../../../core/cache/app_database.dart';
import '../../../core/cache/owner_changed.dart';
import '../../../core/network/idempotency.dart';
import '../domain/progress.dart';
import 'progress_wire.dart';

/// One queued event, as the queue and the screens see it.
class QueuedEvent {
  const QueuedEvent({
    required this.ownerOf,
    required this.rowId,
    required this.key,
    required this.content,
    required this.eventType,
    required this.payload,
    required this.idempotencyKey,
    required this.createdAt,
    required this.attempts,
    required this.nextAttemptAt,
    this.failure,
  });

  /// The user who queued it.
  final String ownerOf;
  final int rowId;
  final ContentKey key;
  final ProgressContent content;
  final ProgressEventType eventType;
  final String payload;
  final String idempotencyKey;
  final DateTime createdAt;
  final int attempts;
  final DateTime nextAttemptAt;

  /// Set once the event cannot be sent as it stands.
  final String? failure;

  bool get isFailed => failure != null;
}

class ProgressQueueStore {
  const ProgressQueueStore(this._db);

  final AppDatabase _db;

  /// Queues one event for [owner] and returns it. The key, event id and body
  /// are made here, once; the row is the only copy that is ever sent.
  /// Queues an event for [owner]. With [isCurrent], the insert happens only
  /// if it still answers true inside the write's transaction, else
  /// [OwnerChanged] is thrown: a write that started before a sign-out can
  /// never land after its purge (transactions run one at a time).
  Future<QueuedEvent> enqueue({
    required String owner,
    required ContentKey key,
    required ProgressEventType type,
    required DateTime now,
    bool Function()? isCurrent,
  }) async {
    final payload = eventPayload(
      eventId: newUuidV4(),
      type: type,
      key: key,
      occurredAt: now,
    );
    final idempotencyKey = newIdempotencyKey();
    final rowId = await _db.transaction(() async {
      if (isCurrent != null && !isCurrent()) throw const OwnerChanged();
      return _db
          .into(_db.pendingProgressEvents)
          .insert(
            PendingProgressEventsCompanion.insert(
              ownerId: owner,
              idempotencyKey: idempotencyKey,
              contentType: key.content.apiTerm,
              contentId: key.id,
              eventType: type.apiTerm,
              payload: payload,
              createdAtMs: now.millisecondsSinceEpoch,
            ),
          );
    });
    return QueuedEvent(
      ownerOf: owner,
      rowId: rowId,
      key: key,
      content: key.content,
      eventType: type,
      payload: payload,
      idempotencyKey: idempotencyKey,
      createdAt: now,
      attempts: 0,
      nextAttemptAt: DateTime.fromMillisecondsSinceEpoch(0, isUtc: true),
    );
  }

  /// The next event of [owner] due at [now], oldest first; failed ones never.
  Future<QueuedEvent?> nextDue(String owner, DateTime now) async {
    final query = _db.select(_db.pendingProgressEvents)
      ..where(
        (row) =>
            row.ownerId.equals(owner) &
            row.failure.isNull() &
            row.nextAttemptAtMs.isSmallerOrEqualValue(
              now.millisecondsSinceEpoch,
            ) &
            row.notBeforeMs.isSmallerOrEqualValue(now.millisecondsSinceEpoch),
      )
      ..orderBy([(row) => OrderingTerm.asc(row.id)])
      ..limit(1);
    final row = await query.getSingleOrNull();
    return row == null ? null : _toEvent(row);
  }

  /// When [owner]'s earliest waiting event becomes due, if any is waiting.
  Future<DateTime?> nextWake(String owner) async {
    final rows = await (_db.select(
      _db.pendingProgressEvents,
    )..where((row) => row.ownerId.equals(owner) & row.failure.isNull())).get();
    int? earliest;
    for (final row in rows) {
      final due = row.nextAttemptAtMs > row.notBeforeMs
          ? row.nextAttemptAtMs
          : row.notBeforeMs;
      if (earliest == null || due < earliest) earliest = due;
    }
    return earliest == null
        ? null
        : DateTime.fromMillisecondsSinceEpoch(earliest, isUtc: true);
  }

  /// Every event [owner] has queued, oldest first, kept current.
  Stream<List<QueuedEvent>> watch(String owner) {
    final query = _db.select(_db.pendingProgressEvents)
      ..where((row) => row.ownerId.equals(owner))
      ..orderBy([(row) => OrderingTerm.asc(row.id)]);
    return query.watch().map((rows) => rows.map(_toEvent).nonNulls.toList());
  }

  /// The server holds it: the row goes.
  Future<void> remove(int rowId) => (_db.delete(
    _db.pendingProgressEvents,
  )..where((row) => row.id.equals(rowId))).go();

  /// A transient failure: one more attempt counted, not sent before [until].
  Future<void> postpone(int rowId, {required DateTime until, int? attempts}) =>
      (_db.update(
        _db.pendingProgressEvents,
      )..where((row) => row.id.equals(rowId))).write(
        PendingProgressEventsCompanion(
          nextAttemptAtMs: Value(until.millisecondsSinceEpoch),
          attempts: attempts == null ? const Value.absent() : Value(attempts),
        ),
      );

  /// The network or the server needs time: none of [owner]'s waiting events
  /// is sent before [until]. Their attempts are not counted — none was made.
  Future<void> deferWaiting(String owner, DateTime until) =>
      (_db.update(_db.pendingProgressEvents)..where(
            (row) =>
                row.ownerId.equals(owner) &
                row.failure.isNull() &
                row.nextAttemptAtMs.isSmallerThanValue(
                  until.millisecondsSinceEpoch,
                ),
          ))
          .write(
            PendingProgressEventsCompanion(
              nextAttemptAtMs: Value(until.millisecondsSinceEpoch),
            ),
          );

  /// The server asked [owner] to wait until [until] (`Retry-After`): none of
  /// their events, waiting or failed, is sent before then, whatever the user
  /// does.
  Future<void> throttle(String owner, DateTime until) =>
      (_db.update(_db.pendingProgressEvents)..where(
            (row) =>
                row.ownerId.equals(owner) &
                row.notBeforeMs.isSmallerThanValue(
                  until.millisecondsSinceEpoch,
                ),
          ))
          .write(
            PendingProgressEventsCompanion(
              notBeforeMs: Value(until.millisecondsSinceEpoch),
            ),
          );

  /// Cannot be sent as it stands: shown to its owner, not retried
  /// automatically, never silently dropped (REQ-CACHE-007).
  Future<void> markFailed(int rowId, String failure) =>
      (_db.update(_db.pendingProgressEvents)
            ..where((row) => row.id.equals(rowId)))
          .write(PendingProgressEventsCompanion(failure: Value(failure)));

  /// The owner asked to try [owner]'s waiting and failed events again now.
  /// The server's `Retry-After` ([throttle]) still holds.
  Future<void> retryAll(String owner) =>
      (_db.update(
        _db.pendingProgressEvents,
      )..where((row) => row.ownerId.equals(owner))).write(
        const PendingProgressEventsCompanion(
          failure: Value(null),
          attempts: Value(0),
          nextAttemptAtMs: Value(0),
        ),
      );

  /// The owner chose to discard [owner]'s failed events (and only those).
  Future<int> discardFailed(String owner) => (_db.delete(
    _db.pendingProgressEvents,
  )..where((row) => row.ownerId.equals(owner) & row.failure.isNotNull())).go();

  static QueuedEvent? _toEvent(PendingProgressEvent row) {
    final content = ProgressContent.fromApi(row.contentType);
    final type = ProgressEventType.fromApi(row.eventType);
    if (content == null || type == null) return null; // never written
    return QueuedEvent(
      ownerOf: row.ownerId,
      rowId: row.id,
      key: ContentKey(content, row.contentId),
      content: content,
      eventType: type,
      payload: row.payload,
      idempotencyKey: row.idempotencyKey,
      createdAt: DateTime.fromMillisecondsSinceEpoch(
        row.createdAtMs,
        isUtc: true,
      ),
      attempts: row.attempts,
      nextAttemptAt: DateTime.fromMillisecondsSinceEpoch(
        row.nextAttemptAtMs,
        isUtc: true,
      ),
      failure: row.failure,
    );
  }
}
