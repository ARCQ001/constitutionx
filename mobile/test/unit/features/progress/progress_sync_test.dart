// Draining the queue — REQ-CACHE-006, REQ-CACHE-007; spec v3.4 §9.5, §9.6.
//
// A real SQLite database (a scratch file) holds the queue; the repository is
// scripted, so each send can be made to succeed, fail, or be held open. The
// clock is a variable the test moves.

import 'dart:async';

import 'package:constitutionx/core/errors/app_error.dart';
import 'package:constitutionx/features/progress/application/progress_sync.dart';
import 'package:constitutionx/features/progress/data/progress_queue_store.dart';
import 'package:constitutionx/features/progress/domain/progress.dart';
import 'package:constitutionx/features/progress/domain/progress_repository.dart';
import 'package:flutter_test/flutter_test.dart';

import '../../../support/progress_queue_support.dart';

class _World {
  _World(this.store, this.repository);

  final ProgressQueueStore store;
  final ScriptedProgressRepository repository;
  DateTime now = DateTime.utc(2026, 10, 12, 9);
  String? owner = 'user-a';

  final reports = <DrainReport>[];

  late final sync = ProgressSync(
    store: store,
    repository: repository,
    owner: () => owner,
    clock: () => now,
  )..reports.listen(reports.add);

  /// Drains, and returns the last round's report.
  Future<DrainReport> drain() async {
    await sync.drain();
    return reports.last;
  }

  Future<QueuedEvent> queue(ContentKey key, {String owner = 'user-a'}) =>
      store.enqueue(
        owner: owner,
        key: key,
        type: ProgressEventType.completed,
        now: now,
      );
}

_World _world() {
  final db = ScratchDatabase.create().open();
  addTearDown(db.close);
  return _World(ProgressQueueStore(db), ScriptedProgressRepository());
}

void main() {
  test(
    'a confirmed event is sent with its stored key and body, then removed',
    () async {
      final world = _world();
      final event = await world.queue(articleA);

      final report = await world.drain();

      expect(world.repository.sent, [
        (key: event.idempotencyKey, payload: event.payload, owner: 'user-a'),
      ]);
      expect(report.results.single.item.key, articleA);
      expect(await world.store.watch('user-a').first, isEmpty);
    },
  );

  test('an answer that never arrived is sent again with the same key and the '
      'same body, even after a restart', () async {
    final scratch = ScratchDatabase.create();
    final db = scratch.open();
    var world = _World(ProgressQueueStore(db), ScriptedProgressRepository());
    final event = await world.queue(articleA);
    world.repository.outcomes.add(offlineOutcome); // the response was lost
    await world.drain();
    await db.close();

    final reopened = scratch.open();
    addTearDown(reopened.close);
    world = _World(ProgressQueueStore(reopened), world.repository)
      ..now = DateTime.utc(2026, 10, 12, 10);
    await world.drain();

    final [first, second] = world.repository.sent;
    expect(second, first);
    expect(first.key, event.idempotencyKey);
    expect(await world.store.watch('user-a').first, isEmpty);
  });

  test('two drains at once never send concurrently, and nothing is sent '
      'twice', () async {
    final world = _world();
    await world.queue(articleA);
    await world.queue(articleB);
    world.repository.gate = Completer<void>();

    final one = world.sync.drain();
    final two = world.sync.drain(); // joins the drain already running
    await pumpEventQueue();
    expect(world.repository.inFlight, 1);
    world.repository.gate!.complete();
    await Future.wait([one, two]);
    await pumpEventQueue();

    expect(world.repository.maxInFlight, 1);
    expect(world.repository.sent, hasLength(2));
    expect({for (final s in world.repository.sent) s.key}, hasLength(2));
    final results = [for (final r in world.reports) ...r.results];
    expect(results, hasLength(2), reason: 'each result reported exactly once');
  });

  test('a transient failure backs off exponentially, stops the drain, and '
      'gives up after the cap — shown, never retried forever', () async {
    final world = _world();
    final event = await world.queue(articleA);
    await world.queue(articleB);

    final waits = <Duration>[];
    for (var attempt = 1; attempt < ProgressSync.maxAttempts; attempt++) {
      world.repository.outcomes.add(offlineOutcome);
      final report = await world.drain();
      expect(report.stoppedBy, const AppError(AppErrorCode.offline));
      waits.add(report.nextWake!.difference(world.now));
      world.now = report.nextWake!;
    }
    expect(waits.take(4).toList(), const [
      Duration(seconds: 5),
      Duration(seconds: 10),
      Duration(seconds: 20),
      Duration(seconds: 40),
    ]);
    expect(waits.every((w) => w <= ProgressSync.maxBackoff), isTrue);
    expect(
      world.repository.sent.every((s) => s.key == event.idempotencyKey),
      isTrue,
      reason: 'the drain stopped before the second event each time',
    );

    world.repository.outcomes.add(offlineOutcome);
    await world.drain(); // the last allowed attempt
    final queue = await world.store.watch('user-a').first;
    expect(queue.first.failure, AppErrorCode.offline.name);
    expect(queue.first.isFailed, isTrue);
  });

  test(
    "a 429 waits for the server's Retry-After before anything is sent",
    () async {
      final world = _world();
      await world.queue(articleA);
      world.repository.outcomes.add(
        const SendTransient(
          AppError(AppErrorCode.rateLimited),
          retryAfter: Duration(seconds: 42),
        ),
      );

      final report = await world.drain();
      expect(report.nextWake, world.now.add(const Duration(seconds: 42)));

      world.now = world.now.add(const Duration(seconds: 41));
      await world.drain();
      expect(world.repository.sent, hasLength(1), reason: 'not yet due');
      world.now = world.now.add(const Duration(seconds: 1));
      await world.drain();
      expect(world.repository.sent, hasLength(2));
    },
  );

  test('"Sync now" never sends before the server\'s Retry-After, for any '
      'event, failed ones included', () async {
    final world = _world();
    final first = await world.queue(articleA);
    final failed = await world.queue(articleB);
    await world.store.markFailed(failed.rowId, 'notFound');
    world.repository.outcomes.add(
      const SendTransient(
        AppError(AppErrorCode.rateLimited),
        retryAfter: Duration(seconds: 30),
      ),
    );
    await world.drain();

    await world.store.retryAll('user-a'); // what "Sync now" does
    world.now = world.now.add(const Duration(seconds: 29));
    await world.drain();
    expect(world.repository.sent, hasLength(1), reason: 'still throttled');

    world.now = world.now.add(const Duration(seconds: 1));
    await world.drain();
    expect(world.repository.sent.map((s) => s.key), [
      first.idempotencyKey,
      first.idempotencyKey,
      failed.idempotencyKey,
    ]);
  });

  test('"Sync now" does bring an ordinary backoff forward', () async {
    final world = _world();
    await world.queue(articleA);
    world.repository.outcomes.add(offlineOutcome);
    await world.drain();

    await world.store.retryAll('user-a');
    await world.drain();

    expect(world.repository.sent, hasLength(2));
  });

  test('a refused event is never resent automatically, and a retry keeps its '
      'key and body', () async {
    final world = _world();
    final event = await world.queue(articleA);
    world.repository.outcomes.add(
      const SendRejected(AppError(AppErrorCode.validationFailed)),
    );
    await world.drain();
    world.now = world.now.add(const Duration(days: 1));
    await world.drain();
    expect(world.repository.sent, hasLength(1));

    await world.store.retryAll('user-a'); // only when the owner asks
    await world.drain();
    final [once, again] = world.repository.sent;
    expect((again.key, again.payload), (once.key, once.payload));
    expect((once.key, once.payload), (event.idempotencyKey, event.payload));
  });

  test('a refused event is kept as failed and the drain moves on', () async {
    final world = _world();
    await world.queue(articleA);
    final next = await world.queue(articleB);
    world.repository.outcomes.addAll([
      const SendRejected(AppError(AppErrorCode.notFound)),
      confirmed(next.idempotencyKey, item: articleB),
    ]);

    final report = await world.drain();

    expect(report.results.single.item.key, articleB);
    final [kept] = await world.store.watch('user-a').first;
    expect((kept.key, kept.failure), (articleA, AppErrorCode.notFound.name));
  });

  test('a session that ended stops the drain and keeps every event', () async {
    final world = _world();
    await world.queue(articleA);
    world.repository.outcomes.add(const SendSessionEnded());

    final report = await world.drain();

    expect(report.stoppedBy, const AppError(AppErrorCode.authSessionExpired));
    final [kept] = await world.store.watch('user-a').first;
    expect((kept.attempts, kept.isFailed), (0, false));
  });

  test("another user's events are never sent, and a switch mid-drain stops "
      'it at once', () async {
    final world = _world();
    await world.queue(articleA, owner: 'user-b');
    await world.queue(articleA);
    await world.queue(articleB);
    world.repository.gate = Completer<void>();

    final draining = world.sync.drain();
    await pumpEventQueue();
    world.owner = 'user-b'; // the session changed while the send was open
    world.repository.gate!.complete();
    await draining;

    expect(world.repository.sent, hasLength(1));
    expect(world.repository.sent.single.owner, 'user-a');
    expect(await world.store.watch('user-b').first, hasLength(1));
    expect(await world.store.watch('user-a').first, hasLength(1));
  });

  test('signed out, nothing is read or sent', () async {
    final world = _world()..owner = null;
    await world.queue(articleA);

    final report = await world.drain();

    expect(report.owner, isNull);
    expect(world.repository.sent, isEmpty);
  });
}
