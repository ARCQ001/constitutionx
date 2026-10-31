/// The app's local database — section 8.1 (Drift), section 31 (REQ-CACHE-006,
/// REQ-CACHE-007, REQ-CACHE-010); spec v3.4 REQ-API-014.
///
/// Two tables, both scoped to the user who created each row (`owner_id`, the
/// session's `sub`), and neither holding a password or token:
///
/// - [PendingProgressEvents]: the durable progress-event queue. A row is
///   written once, with its `Idempotency-Key` and the exact request body,
///   before the first send, and is never edited afterwards except for its
///   retry bookkeeping. It survives termination and an answer that never
///   arrived; it leaves only when the server confirms it, or when its owner
///   discards it, signs out or deletes the account.
/// - [PendingQuizSubmissions]: the one in-flight attempt per user and quiz,
///   with its key and exact body, kept from just before the send until the
///   server's answer is known, so an ambiguous outcome is retried with the same
///   key after a restart. It is never sent without the user asking.
///
/// Schema history. Nothing has been released, but developer and test devices
/// may hold an earlier file, so every version upgrades in place and never
/// drops a row:
///
/// - 1: the two tables. Early builds of version 1 lacked
///   `pending_progress_events.not_before_ms`;
/// - 2: adds `pending_quiz_submissions.not_before_ms` (the server's
///   `Retry-After` for an unresolved attempt), and the progress column where
///   an early version-1 file lacks it;
/// - 3: adds the Learn tables (ADR 0019) — [CachedContent], the offline copy
///   of served Constitution text, labelled with its edition; [ReadingPositions],
///   each user's place in what they read; [LocalSettings], device preferences
///   such as the reader's text size. Created in place: no existing row changes.
library;

import 'package:drift/drift.dart';

part 'app_database.g.dart';

/// One queued progress event (REQ-PRG-004 body, without `user_id`).
class PendingProgressEvents extends Table {
  IntColumn get id => integer().autoIncrement()();

  /// The session `sub` that created the row. Sent only under that session.
  TextColumn get ownerId => text()();

  /// Generated once, before the first send (REQ-CACHE-006).
  TextColumn get idempotencyKey => text().unique()();

  /// `article` or `learn_module` (the API term).
  TextColumn get contentType => text()();
  TextColumn get contentId => text()();

  /// `started` or `completed`.
  TextColumn get eventType => text()();

  /// The exact JSON body sent every time: never rebuilt.
  TextColumn get payload => text()();

  IntColumn get createdAtMs => integer()();

  /// Transient failures so far; reset only by an explicit retry.
  IntColumn get attempts => integer().withDefault(const Constant(0))();

  /// Not sent automatically before this instant (backoff). "Sync now" may
  /// bring it forward.
  IntColumn get nextAttemptAtMs => integer().withDefault(const Constant(0))();

  /// Not sent at all before this instant: the server's `Retry-After`. Nothing
  /// the user does brings it forward.
  IntColumn get notBeforeMs => integer().withDefault(const Constant(0))();

  /// Set when the event cannot be sent as it is: an error code name. Such a
  /// row is shown to its owner and never retried automatically.
  TextColumn get failure => text().nullable()();
}

/// One quiz attempt whose answer from the server is not yet known.
class PendingQuizSubmissions extends Table {
  IntColumn get id => integer().autoIncrement()();
  TextColumn get ownerId => text()();
  TextColumn get quizId => text()();
  TextColumn get idempotencyKey => text().unique()();

  /// The exact JSON body: the quiz version and canonical answers.
  TextColumn get payload => text()();

  IntColumn get createdAtMs => integer()();

  /// Not sent again before this instant: the server's `Retry-After` for this
  /// attempt (schema 2). Survives a restart; nothing the user does brings it
  /// forward.
  IntColumn get notBeforeMs => integer().withDefault(const Constant(0))();

  @override
  List<Set<Column>> get uniqueKeys => [
    {ownerId, quizId},
  ];
}

/// One served Constitution document kept for reading offline: the outline,
/// a unit, an Article or an explanation, exactly as the server sent it.
/// Official text is not user data, so rows are not owner-scoped; the edition
/// says what the copy is a copy of, and is shown wherever the copy is read.
class CachedContent extends Table {
  /// `outline`, `unit:<id>`, `article:<id>`, `explanation:<id>`, `pack`.
  TextColumn get key => text()();

  /// The source version the document belongs to, e.g. `2026-05-01`.
  TextColumn get edition => text()();

  /// The server's JSON for the document (its `data`), never edited.
  TextColumn get json => text()();

  IntColumn get savedAtMs => integer()();

  @override
  Set<Column> get primaryKey => {key};
}

/// Where a user last was in something they read: the "Continue reading"
/// entry and the scroll position restored when it is opened again.
class ReadingPositions extends Table {
  IntColumn get id => integer().autoIncrement()();
  TextColumn get ownerId => text()();

  /// `article:<id>` or `unit:<id>`.
  TextColumn get itemKey => text()();

  /// What to show in "Continue reading", e.g. `Article 21A — Right to education`.
  TextColumn get label => text()();

  /// The scroll offset, in logical pixels.
  RealColumn get offset => real().withDefault(const Constant(0))();

  IntColumn get updatedAtMs => integer()();

  @override
  List<Set<Column>> get uniqueKeys => [
    {ownerId, itemKey},
  ];
}

/// Device preferences that are not secrets and not anyone's data.
class LocalSettings extends Table {
  TextColumn get key => text()();
  TextColumn get value => text()();

  @override
  Set<Column> get primaryKey => {key};
}

@DriftDatabase(
  tables: [
    PendingProgressEvents,
    PendingQuizSubmissions,
    CachedContent,
    ReadingPositions,
    LocalSettings,
  ],
)
class AppDatabase extends _$AppDatabase {
  AppDatabase(super.executor);

  @override
  int get schemaVersion => 3;

  @override
  MigrationStrategy get migration => MigrationStrategy(
    onCreate: (migrator) => migrator.createAll(),
    onUpgrade: (migrator, from, to) async {
      if (from < 2) {
        await _addIfMissing(
          migrator,
          pendingProgressEvents,
          pendingProgressEvents.notBeforeMs,
        );
        await _addIfMissing(
          migrator,
          pendingQuizSubmissions,
          pendingQuizSubmissions.notBeforeMs,
        );
      }
      if (from < 3) {
        await migrator.createTable(cachedContent);
        await migrator.createTable(readingPositions);
        await migrator.createTable(localSettings);
      }
    },
  );

  Future<void> _addIfMissing(
    Migrator migrator,
    TableInfo<Table, Object?> table,
    GeneratedColumn<Object> column,
  ) async {
    final columns = await customSelect(
      'PRAGMA table_info(${table.actualTableName})',
    ).get();
    final present = columns.any(
      (row) => row.read<String>('name') == column.name,
    );
    if (!present) await migrator.addColumn(table, column);
  }

  /// Removes every row [ownerId] owns: an explicit sign-out or account
  /// deletion (REQ-CACHE-010). One transaction, so nothing is half-removed.
  Future<void> purgeOwner(String ownerId) => transaction(() async {
    await (delete(
      pendingProgressEvents,
    )..where((row) => row.ownerId.equals(ownerId))).go();
    await (delete(
      pendingQuizSubmissions,
    )..where((row) => row.ownerId.equals(ownerId))).go();
    await (delete(
      readingPositions,
    )..where((row) => row.ownerId.equals(ownerId))).go();
  });

  /// How many rows belong to anyone other than [ownerId] (everyone, when it
  /// is null): what signing in as [ownerId] would discard.
  Future<int> pendingCountExcept(String? ownerId) async {
    final events = pendingProgressEvents.id.count();
    final quizzes = pendingQuizSubmissions.id.count();
    final eventQuery = selectOnly(pendingProgressEvents)..addColumns([events]);
    final quizQuery = selectOnly(pendingQuizSubmissions)..addColumns([quizzes]);
    if (ownerId != null) {
      eventQuery.where(pendingProgressEvents.ownerId.equals(ownerId).not());
      quizQuery.where(pendingQuizSubmissions.ownerId.equals(ownerId).not());
    }
    final eventRow = await eventQuery.getSingle();
    final quizRow = await quizQuery.getSingle();
    return (eventRow.read(events) ?? 0) + (quizRow.read(quizzes) ?? 0);
  }

  /// Removes every row not owned by [ownerId] (all of them, when it is null):
  /// a confirmed switch to another account. [ownerId]'s own rows stay. One
  /// transaction, so nothing is half-removed.
  Future<void> purgeAllExcept(String? ownerId) => transaction(() async {
    final events = delete(pendingProgressEvents);
    final quizzes = delete(pendingQuizSubmissions);
    if (ownerId != null) {
      events.where((row) => row.ownerId.equals(ownerId).not());
      quizzes.where((row) => row.ownerId.equals(ownerId).not());
    }
    await events.go();
    await quizzes.go();
    final positions = delete(readingPositions);
    if (ownerId != null) {
      positions.where((row) => row.ownerId.equals(ownerId).not());
    }
    await positions.go();
  });

  /// How much unsynced work [ownerId] has, kept current.
  Stream<int> watchPendingCount(String ownerId) {
    final events = pendingProgressEvents.id.count();
    final query = selectOnly(pendingProgressEvents)
      ..addColumns([events])
      ..where(pendingProgressEvents.ownerId.equals(ownerId));
    final quizzes = pendingQuizSubmissions.id.count();
    final quizQuery = selectOnly(pendingQuizSubmissions)
      ..addColumns([quizzes])
      ..where(pendingQuizSubmissions.ownerId.equals(ownerId));
    return query.watchSingle().asyncMap((row) async {
      final quizRow = await quizQuery.getSingle();
      return (row.read(events) ?? 0) + (quizRow.read(quizzes) ?? 0);
    });
  }
}
