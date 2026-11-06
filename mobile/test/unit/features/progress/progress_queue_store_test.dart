// The durable queue over a real SQLite file — REQ-CACHE-006, REQ-CACHE-007,
// REQ-CACHE-010; spec v3.4 REQ-API-014.
//
// Every test here uses a real database file in a scratch directory: an event
// written, the database closed and opened again (an app restart), the same
// row — same key, same body — comes back.

import 'dart:convert';

import 'package:constitutionx/features/progress/data/progress_queue_store.dart';
import 'package:constitutionx/features/progress/domain/progress.dart';
import 'package:flutter_test/flutter_test.dart';

import '../../../support/progress_queue_support.dart';

final _now = DateTime.utc(2026, 10, 12, 9, 30);

void main() {
  test('an event is written once with its key and exact body, and survives a '
      'restart unchanged', () async {
    final scratch = ScratchDatabase.create();
    final first = scratch.open();
    final queued = await ProgressQueueStore(first).enqueue(
      owner: 'user-a',
      key: articleA,
      type: ProgressEventType.completed,
      now: _now,
    );
    await first.close();

    final reopened = scratch.open();
    addTearDown(reopened.close);
    final again = await ProgressQueueStore(reopened).nextDue('user-a', _now);

    expect(again?.idempotencyKey, queued.idempotencyKey);
    expect(again?.payload, queued.payload);
    expect(
      RegExp(r'^[A-Za-z0-9._:-]{8,128}$').hasMatch(queued.idempotencyKey),
      isTrue,
    );
    expect(jsonDecode(queued.payload), {
      'event_id': isA<String>(),
      'event_type': 'completed',
      'module': 'articles',
      'content_type': 'article',
      'content_id': 'article-a',
      'occurred_at': '2026-10-12T09:30:00.000Z',
      'properties': <String, Object?>{},
    });
    expect(queued.payload, isNot(contains('user')), reason: 'no user_id sent');
  });

  test('two events never share a key or an event id', () async {
    final db = ScratchDatabase.create().open();
    addTearDown(db.close);
    final store = ProgressQueueStore(db);

    final one = await store.enqueue(
      owner: 'user-a',
      key: articleA,
      type: ProgressEventType.completed,
      now: _now,
    );
    final two = await store.enqueue(
      owner: 'user-a',
      key: articleA,
      type: ProgressEventType.completed,
      now: _now,
    );

    expect(one.idempotencyKey, isNot(two.idempotencyKey));
    expect(
      jsonDecode(one.payload)['event_id'],
      isNot(jsonDecode(two.payload)['event_id']),
    );
  });

  test('a row is only ever seen for the user who queued it', () async {
    final db = ScratchDatabase.create().open();
    addTearDown(db.close);
    final store = ProgressQueueStore(db);
    await store.enqueue(
      owner: 'user-a',
      key: articleA,
      type: ProgressEventType.started,
      now: _now,
    );

    expect(await store.nextDue('user-b', _now), isNull);
    expect(await store.watch('user-b').first, isEmpty);
    expect(await store.watch('user-a').first, hasLength(1));
  });

  test('a postponed event is not due before its time; a failed one never is '
      'until the owner retries', () async {
    final db = ScratchDatabase.create().open();
    addTearDown(db.close);
    final store = ProgressQueueStore(db);
    final event = await store.enqueue(
      owner: 'user-a',
      key: articleA,
      type: ProgressEventType.completed,
      now: _now,
    );

    final later = _now.add(const Duration(seconds: 30));
    await store.postpone(event.rowId, until: later, attempts: 1);
    expect(await store.nextDue('user-a', _now), isNull);
    expect(await store.nextWake('user-a'), later);
    expect((await store.nextDue('user-a', later))?.attempts, 1);

    await store.markFailed(event.rowId, 'validationFailed');
    expect(await store.nextDue('user-a', later), isNull);
    expect((await store.watch('user-a').first).single.isFailed, isTrue);

    await store.retryAll('user-a');
    final retried = await store.nextDue('user-a', _now);
    expect((retried?.attempts, retried?.failure), (0, null));
    expect(retried?.idempotencyKey, event.idempotencyKey); // same key, always
  });

  test('discarding removes only the failed events', () async {
    final db = ScratchDatabase.create().open();
    addTearDown(db.close);
    final store = ProgressQueueStore(db);
    final failed = await store.enqueue(
      owner: 'user-a',
      key: articleA,
      type: ProgressEventType.completed,
      now: _now,
    );
    await store.enqueue(
      owner: 'user-a',
      key: articleB,
      type: ProgressEventType.completed,
      now: _now,
    );
    await store.markFailed(failed.rowId, 'notFound');

    expect(await store.discardFailed('user-a'), 1);
    final left = await store.watch('user-a').first;
    expect([for (final e in left) e.key], [articleB]);
  });

  test(
    "purging an owner removes everything they queued, and nobody else's",
    () async {
      final db = ScratchDatabase.create().open();
      addTearDown(db.close);
      final store = ProgressQueueStore(db);
      for (final owner in ['user-a', 'user-b']) {
        await store.enqueue(
          owner: owner,
          key: articleA,
          type: ProgressEventType.completed,
          now: _now,
        );
      }
      expect(await db.watchPendingCount('user-a').first, 1);

      await db.purgeOwner('user-a');

      expect(await store.watch('user-a').first, isEmpty);
      expect(await store.watch('user-b').first, hasLength(1));
      expect(await db.watchPendingCount('user-a').first, 0);
    },
  );
}
