// What the progress screens are given — section 23, section 24, REQ-CACHE-008;
// ADR 0014 (replays never count twice).
//
// The real controller, queue and drain over a real in-memory SQLite database;
// the repository is scripted.

import 'dart:async';

import 'package:constitutionx/core/cache/database_provider.dart';
import 'package:constitutionx/core/security/session_owner.dart';
import 'package:constitutionx/features/progress/application/progress_controller.dart';
import 'package:constitutionx/features/progress/application/progress_state.dart';
import 'package:constitutionx/features/progress/domain/progress.dart';
import 'package:constitutionx/shared/models/view_state.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';

import '../../../support/fake_auth_app.dart';
import '../../../support/progress_queue_support.dart';

class _App {
  _App() {
    addTearDown(db.close);
    addTearDown(container.dispose);
  }

  final db = memoryDatabase();
  final repository = ScriptedProgressRepository();
  String? owner = 'user-a';

  late final container = ProviderContainer(
    overrides: [
      appDatabaseProvider.overrideWithValue(db),
      progressRepositoryProvider.overrideWithValue(repository),
      sessionOwnerProvider.overrideWithValue(() => owner),
      localClockProvider.overrideWithValue(() => DateTime.utc(2026, 10, 12, 9)),
    ],
  );

  ProgressController get controller =>
      container.read(progressControllerProvider.notifier);

  ProgressState get state => container.read(progressControllerProvider);
}

void main() {
  test('a new confirmation is announced once with its XP; the total is the '
      "server's, re-read, never summed here", () async {
    final app = _App()
      ..repository.summary = const GamificationSummary(
        xpTotal: 5,
        streakDays: 1,
      );
    app.container.listen(progressControllerProvider, (_, _) {});

    await app.controller.record(articleA, ProgressEventType.completed);
    await app.controller.sync();
    await pumpEventQueue();

    expect((app.state.award.xp, app.state.award.sequence), (5, 1));
    expect(
      app.state.summary,
      const ViewState.success(GamificationSummary(xpTotal: 5, streakDays: 1)),
    );
    expect(app.state.itemOf(articleA).confirmed, ProgressStatus.completed);
    expect(app.state.queued, isEmpty);
  });

  test("a replayed answer is applied but never announced or counted", () async {
    final app = _App();
    app.container.listen(progressControllerProvider, (_, _) {});
    app.repository.outcomes.add(confirmed('k', xp: 5, replayed: true));

    await app.controller.record(articleA, ProgressEventType.completed);
    await app.controller.sync();

    expect(app.state.award.sequence, 0, reason: 'no new XP announced');
    expect(app.state.itemOf(articleA).confirmed, ProgressStatus.completed);
  });

  test('a delayed summary never replaces a newer one', () async {
    final app = _App();
    app.container.listen(progressControllerProvider, (_, _) {});
    final older = Completer<GamificationSummary>();
    final newer = Completer<GamificationSummary>();
    app.repository.summaries.addAll([older, newer]);

    final first = app.controller.refreshSummary();
    final second = app.controller.refreshSummary();
    newer.complete(const GamificationSummary(xpTotal: 30, streakDays: 3));
    await second;
    older.complete(const GamificationSummary(xpTotal: 10, streakDays: 1));
    await first;

    expect(
      app.state.summary,
      const ViewState.success(GamificationSummary(xpTotal: 30, streakDays: 3)),
    );
  });

  test('a stale read never undoes a completion already confirmed', () async {
    final app = _App();
    app.container.listen(progressControllerProvider, (_, _) {});
    await app.controller.record(articleA, ProgressEventType.completed);
    await app.controller.sync();
    // The server's list was read before the completion reached it.
    app.repository.items = const [
      ProgressItem(key: articleA, status: ProgressStatus.inProgress),
    ];

    await app.controller.load();

    expect(app.state.itemOf(articleA).confirmed, ProgressStatus.completed);
  });

  test('a queued event shows as waiting, never as confirmed', () async {
    final app = _App();
    app.container.listen(progressControllerProvider, (_, _) {});
    app.repository.outcomes.add(offlineOutcome);

    await app.controller.record(articleA, ProgressEventType.completed);
    await app.controller.sync();
    await pumpEventQueue();

    final item = app.state.itemOf(articleA);
    expect(item.confirmed, isNull);
    expect(item.queued, ProgressEventType.completed);
    expect(app.state.waiting, hasLength(1));
    expect(app.state.syncProblem?.code.name, 'offline');
  });

  test("answers that arrive after the account changed are not applied for "
      'the new one', () async {
    final app = _App();
    app.container.listen(progressControllerProvider, (_, _) {});
    app.repository.gate = Completer<void>();

    await app.controller.record(articleA, ProgressEventType.completed);
    final syncing = app.controller.sync();
    await pumpEventQueue();
    app.owner = 'user-b';
    app.repository.gate!.complete();
    await syncing;

    expect(app.state.confirmed, isEmpty);
    expect(app.state.award.sequence, 0);
  });

  test('a record that began before sign-out never lands after it', () async {
    final app = _App();
    app.container.listen(progressControllerProvider, (_, _) {});

    final recording = app.controller.record(
      articleA,
      ProgressEventType.completed,
    );
    app.owner = null; // signed out (and purged) before the write ran

    expect(await recording, isFalse);
    expect(await app.db.watchPendingCount('user-a').first, 0);
    expect(app.repository.sent, isEmpty);
  });

  test('without a session nothing is queued or sent', () async {
    final app = _App()..owner = null;

    expect(
      await app.controller.record(articleA, ProgressEventType.completed),
      isFalse,
    );
    await app.controller.sync();

    expect(app.repository.sent, isEmpty);
    expect(await app.db.watchPendingCount('user-a').first, 0);
  });

  test('failed events can be retried or discarded by their owner', () async {
    final app = _App();
    app.container.listen(progressControllerProvider, (_, _) {});
    final store = app.container.read(progressQueueStoreProvider);
    Future<void> failed(ContentKey key) async {
      final event = await store.enqueue(
        owner: 'user-a',
        key: key,
        type: ProgressEventType.completed,
        now: DateTime.utc(2026, 10, 12, 9),
      );
      await store.markFailed(event.rowId, 'notFound');
    }

    await failed(articleA);
    await pumpEventQueue();
    expect(app.state.failed, hasLength(1));

    await app.controller.retryAll();
    await pumpEventQueue();
    expect(app.state.queued, isEmpty, reason: 'sent again and confirmed');
    expect(app.state.itemOf(articleA).confirmed, ProgressStatus.completed);

    await failed(articleB);
    await pumpEventQueue();
    await app.controller.discardFailed();
    await pumpEventQueue();
    expect(app.state.queued, isEmpty);
    expect(app.repository.sent, hasLength(1), reason: 'discarded, never sent');
  });
}
