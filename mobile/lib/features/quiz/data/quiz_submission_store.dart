/// The attempt whose answer is not yet known — section 22 (REQ-QZ-005); spec
/// v3.4 REQ-API-014.
///
/// One row per user and quiz, written with the attempt's key and exact body
/// before the first send, removed once the server's answer is known. After an
/// ambiguous failure or a restart the same row is sent again, so the server
/// returns the original result instead of recording a second attempt. Nothing
/// here sends on its own: a submission is only ever sent when the user asks.
library;

import 'package:drift/drift.dart';

import '../../../core/cache/app_database.dart';
import '../../../core/cache/owner_changed.dart';
import '../../../core/network/idempotency.dart';

class PendingSubmission {
  const PendingSubmission({
    required this.quizId,
    required this.key,
    required this.payload,
    this.notBefore,
  });

  final String quizId;
  final String key;
  final String payload;

  /// The server's `Retry-After` deadline for this attempt, if it gave one.
  final DateTime? notBefore;
}

class QuizSubmissionStore {
  const QuizSubmissionStore(this._db);

  final AppDatabase _db;

  /// [owner]'s attempt on [quizId] that has not been answered, if any.
  Future<PendingSubmission?> find(String owner, String quizId) async {
    final row =
        await (_db.select(_db.pendingQuizSubmissions)
              ..where((r) => r.ownerId.equals(owner) & r.quizId.equals(quizId)))
            .getSingleOrNull();
    return row == null
        ? null
        : PendingSubmission(
            quizId: row.quizId,
            key: row.idempotencyKey,
            payload: row.payload,
            notBefore: row.notBeforeMs == 0
                ? null
                : DateTime.fromMillisecondsSinceEpoch(
                    row.notBeforeMs,
                    isUtc: true,
                  ),
          );
  }

  /// The server asked for time (`Retry-After`): [owner]'s attempt on [quizId]
  /// is not sent again before [until], even after a restart. Its key and body
  /// are untouched.
  Future<void> throttle(String owner, String quizId, DateTime until) =>
      (_db.update(
        _db.pendingQuizSubmissions,
      )..where((r) => r.ownerId.equals(owner) & r.quizId.equals(quizId))).write(
        PendingQuizSubmissionsCompanion(
          notBeforeMs: Value(until.millisecondsSinceEpoch),
        ),
      );

  /// Begins a new attempt: a new key with [payload], stored before any send.
  /// If [owner] already has one for [quizId], that one is returned unchanged,
  /// so a second tap can never make a second attempt. With [isCurrent], the
  /// write happens only while it answers true, else [OwnerChanged] is thrown.
  Future<PendingSubmission> begin({
    required String owner,
    required String quizId,
    required String payload,
    required DateTime now,
    bool Function()? isCurrent,
  }) => _db.transaction(() async {
    if (isCurrent != null && !isCurrent()) throw const OwnerChanged();
    final existing = await find(owner, quizId);
    if (existing != null) return existing;
    final key = newIdempotencyKey();
    await _db
        .into(_db.pendingQuizSubmissions)
        .insert(
          PendingQuizSubmissionsCompanion.insert(
            ownerId: owner,
            quizId: quizId,
            idempotencyKey: key,
            payload: payload,
            createdAtMs: now.millisecondsSinceEpoch,
          ),
        );
    return PendingSubmission(quizId: quizId, key: key, payload: payload);
  });

  /// The server's answer is known (graded or refused): the row goes.
  Future<void> finish(String owner, String quizId) => (_db.delete(
    _db.pendingQuizSubmissions,
  )..where((r) => r.ownerId.equals(owner) & r.quizId.equals(quizId))).go();
}
