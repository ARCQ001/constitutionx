// What a session's end does to the work kept on this device — REQ-CACHE-007,
// REQ-CACHE-010; ADR 0011 (D7); section 47.1.
//
// The whole app's providers over a scripted API and a real in-memory SQLite
// database, signed in as `user-a` with another user's rows also present.
// Sign-out and a deletion that succeeds remove everything `user-a` has queued
// (progress and quiz attempts) and nothing of anyone else's; a deletion that
// fails keeps both the work and the session; the warning counts both kinds.

import 'package:constitutionx/core/cache/app_database.dart';
import 'package:constitutionx/core/cache/local_user_data.dart';
import 'package:constitutionx/core/security/token_store.dart';
import 'package:constitutionx/features/auth/application/auth_controller.dart';
import 'package:constitutionx/features/auth/data/account_remote_data_source.dart';
import 'package:constitutionx/features/profile/application/delete_account_controller.dart';
import 'package:constitutionx/features/progress/data/progress_queue_store.dart';
import 'package:constitutionx/features/progress/domain/progress.dart';
import 'package:constitutionx/features/quiz/data/quiz_submission_store.dart';
import 'package:constitutionx/shared/models/view_state.dart';
import 'package:flutter_test/flutter_test.dart';

import '../../../support/fake_api_adapter.dart';
import '../../../support/fake_auth_app.dart';
import '../../../support/fake_token_store.dart';

const Map<String, Object?> _receipt = {
  'data': {
    'status': 'deletion_requested',
    'deletion_requested_at': '2026-10-11T10:00:00Z',
    'purge_after': '2026-11-10T10:00:00Z',
  },
  'meta': <String, Object?>{},
};

final _now = DateTime.utc(2026, 10, 12, 9);

/// One queued progress event and one unanswered quiz attempt for [owner].
Future<void> _pendingWork(AppDatabase db, String owner) async {
  await ProgressQueueStore(db).enqueue(
    owner: owner,
    key: const ContentKey(ProgressContent.article, 'article-a'),
    type: ProgressEventType.completed,
    now: _now,
  );
  await QuizSubmissionStore(db).begin(
    owner: owner,
    quizId: 'quiz-1',
    payload: '{"version":"v","answers":[]}',
    now: _now,
  );
}

Future<(FakeAuthApp, AppDatabase)> _start() async {
  final db = memoryDatabase();
  addTearDown(db.close);
  await _pendingWork(db, 'user-a');
  await _pendingWork(db, 'user-b');
  final app = await FakeAuthApp.start(access: jwtFor('user-a'), database: db);
  return (app, db);
}

Future<int> _count(AppDatabase db, String owner) =>
    db.watchPendingCount(owner).first;

void main() {
  test('the sign-out warning counts queued progress and unanswered quiz '
      'attempts, and warns even when the count cannot be read', () async {
    final (app, _) = await _start();
    final container = app.container();

    final unsynced = await unsyncedNow(
      container.read(localUserDataProvider),
      'user-a',
    );

    expect(unsynced, 2);
    expect(
      signOutMessage(unsynced),
      contains(
        "2 updates on this device haven't synced yet (progress or quiz "
        'answers) and will be discarded',
      ),
    );
    expect(signOutMessage(null), contains('will be discarded'));
    expect(signOutMessage(0), isNot(contains('discarded')));
  });

  test("signing out removes all of this user's pending work and nobody "
      "else's", () async {
    final (app, db) = await _start();
    final container = app.container();

    await container.read(authControllerProvider.notifier).signOut();

    expect(container.read(activeSessionProvider).tokens, isNull);
    expect(await _count(db, 'user-a'), 0);
    expect(await _count(db, 'user-b'), 2, reason: 'kept, never sent');
  });

  test('a deletion that succeeds removes all of the account\'s pending work, '
      'after its tokens are gone', () async {
    final (app, db) = await _start();
    app.api.on('DELETE', mePath, (_) => json(202, _receipt));
    final container = app.container();
    final sub = container.listen(deleteAccountControllerProvider, (_, _) {});
    addTearDown(sub.close);

    await container
        .read(deleteAccountControllerProvider.notifier)
        .submit('fixture password');

    expect(
      container.read(deleteAccountControllerProvider).request,
      isA<ViewSuccess<Object?>>(),
    );
    expect(container.read(activeSessionProvider).tokens, isNull);
    expect(await _count(db, 'user-a'), 0);
    expect(await _count(db, 'user-b'), 2);
  });

  for (final (name, status, code) in [
    ('a wrong password', 401, 'AUTH_INVALID_CREDENTIALS'),
    ('an unavailable service', 503, 'UPSTREAM_UNAVAILABLE'),
  ]) {
    test('a deletion refused by $name keeps the pending work and the '
        'session', () async {
      final (app, db) = await _start();
      app.api.on('DELETE', mePath, (_) => json(status, envelope(code)));
      final container = app.container();
      final sub = container.listen(deleteAccountControllerProvider, (_, _) {});
      addTearDown(sub.close);

      await container
          .read(deleteAccountControllerProvider.notifier)
          .submit('fixture password');

      expect(container.read(activeSessionProvider).tokens, isNotNull);
      expect(await _count(db, 'user-a'), 2);
    });
  }

  test('a session that ends without sign-out keeps the work for the same '
      'user', () async {
    final (app, db) = await _start();
    final container = app.container();

    await container.read(authControllerProvider.notifier).endSession();

    expect(container.read(activeSessionProvider).tokens, isNull);
    expect(await _count(db, 'user-a'), 2);
  });
}
