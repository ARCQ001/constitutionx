// The local database upgrades in place — section 31; schema history in
// `app_database.dart`.
//
// Nothing has been released, but developer and test devices may hold a file
// from an earlier build. Each test writes such a file with raw SQL (real
// SQLite, a scratch file), opens it with the current [AppDatabase], and checks
// that every row survives and the new columns exist.

import 'dart:io';

import 'package:constitutionx/core/cache/app_database.dart';
import 'package:constitutionx/features/quiz/data/quiz_submission_store.dart';
import 'package:drift/backends.dart';
import 'package:drift/drift.dart' show OpeningDetails;
import 'package:drift/native.dart';
import 'package:flutter_test/flutter_test.dart';

const _quizTable = """
CREATE TABLE pending_quiz_submissions (
  id INTEGER NOT NULL PRIMARY KEY AUTOINCREMENT,
  owner_id TEXT NOT NULL,
  quiz_id TEXT NOT NULL,
  idempotency_key TEXT NOT NULL UNIQUE,
  payload TEXT NOT NULL,
  created_at_ms INTEGER NOT NULL,
  UNIQUE (owner_id, quiz_id)
)""";

String _progressTable({required bool withNotBefore}) =>
    """
CREATE TABLE pending_progress_events (
  id INTEGER NOT NULL PRIMARY KEY AUTOINCREMENT,
  owner_id TEXT NOT NULL,
  idempotency_key TEXT NOT NULL UNIQUE,
  content_type TEXT NOT NULL,
  content_id TEXT NOT NULL,
  event_type TEXT NOT NULL,
  payload TEXT NOT NULL,
  created_at_ms INTEGER NOT NULL,
  attempts INTEGER NOT NULL DEFAULT 0,
  next_attempt_at_ms INTEGER NOT NULL DEFAULT 0,
  ${withNotBefore ? 'not_before_ms INTEGER NOT NULL DEFAULT 0,' : ''}
  failure TEXT NULL
)""";

/// Opens a file without any schema of its own, as a raw executor.
class _Raw implements QueryExecutorUser {
  @override
  int get schemaVersion => 1;

  @override
  Future<void> beforeOpen(QueryExecutor executor, OpeningDetails details) =>
      Future.value();
}

Future<File> _version1File({required bool withNotBefore}) async {
  final dir = Directory.systemTemp.createTempSync('cx_migration_test_');
  addTearDown(() => dir.deleteSync(recursive: true));
  final file = File('${dir.path}/app.sqlite');
  final raw = NativeDatabase(file);
  await raw.ensureOpen(_Raw());
  for (final statement in [
    _progressTable(withNotBefore: withNotBefore),
    _quizTable,
    "INSERT INTO pending_progress_events (owner_id, idempotency_key, "
        "content_type, content_id, event_type, payload, created_at_ms) VALUES "
        "('user-a', 'key-progress-1', 'article', 'article-a', 'completed', "
        "'{\"event_id\":\"e-1\"}', 1)",
    "INSERT INTO pending_quiz_submissions (owner_id, quiz_id, "
        "idempotency_key, payload, created_at_ms) VALUES ('user-a', 'quiz-1', "
        "'key-quiz-1', '{\"version\":\"v\",\"answers\":[]}', 1)",
    'PRAGMA user_version = 1',
  ]) {
    await raw.runCustom(statement);
  }
  await raw.close();
  return file;
}

void main() {
  for (final withNotBefore in [false, true]) {
    test(
      'a version-1 file ${withNotBefore ? 'with' : 'without'} the progress '
      'throttle column upgrades to the current version keeping every row, key and body',
      () async {
        final file = await _version1File(withNotBefore: withNotBefore);
        final db = AppDatabase(NativeDatabase(file));
        addTearDown(db.close);

        expect(await db.watchPendingCount('user-a').first, 2);
        final pending = await QuizSubmissionStore(db).find('user-a', 'quiz-1');
        expect(
          (pending!.key, pending.payload, pending.notBefore),
          ('key-quiz-1', '{"version":"v","answers":[]}', null),
        );
        final event = await db.select(db.pendingProgressEvents).getSingle();
        expect(
          (event.idempotencyKey, event.payload, event.notBeforeMs),
          ('key-progress-1', '{"event_id":"e-1"}', 0),
        );

        final until = DateTime.utc(2026, 10, 12, 9, 0, 30);
        await QuizSubmissionStore(db).throttle('user-a', 'quiz-1', until);
        final throttled = await QuizSubmissionStore(
          db,
        ).find('user-a', 'quiz-1');
        expect(throttled!.notBefore, until);
        final version = await db
            .customSelect('PRAGMA user_version')
            .getSingle();
        expect(version.read<int>('user_version'), db.schemaVersion);
        // Version 3 (ADR 0019) adds the Learn tables in place, empty and usable.
        await db
            .into(db.localSettings)
            .insert(
              LocalSettingsCompanion.insert(
                key: 'reader.text_scale',
                value: '1.15',
              ),
            );
        expect(await db.select(db.localSettings).get(), hasLength(1));
        expect(await db.select(db.cachedContent).get(), isEmpty);
        expect(await db.select(db.readingPositions).get(), isEmpty);
      },
    );
  }
}
