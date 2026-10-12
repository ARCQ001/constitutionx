// Progress end to end — section 24, section 31 (REQ-CACHE-006 to 010); spec
// v3.4 REQ-API-014; ADR 0014.
//
// The whole app over scripted APIs and a real in-memory SQLite database,
// signed in with JWT-shaped tokens so each session has an owner. The Progress
// API behaves like the server: one record per key, replays marked as such.

import 'package:constitutionx/core/cache/app_database.dart';
import 'package:constitutionx/core/cache/database_provider.dart';
import 'package:constitutionx/core/routing/app_router.dart';
import 'package:constitutionx/features/progress/data/progress_queue_store.dart';
import 'package:constitutionx/features/progress/domain/progress.dart';
import 'package:constitutionx/shared/components/app_badge.dart';
import 'package:constitutionx/shared/components/app_button.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

import '../support/fake_auth_app.dart';
import '../support/fake_token_store.dart';
import '../support/part_iii_api.dart';
import '../support/progress_api.dart';

Future<(FakeAuthApp, FakeProgressServer, AppDatabase)> _start(
  WidgetTester tester, {
  String owner = 'user-a',
  AppDatabase? database,
}) async {
  final db = database ?? memoryDatabase();
  if (database == null) addTearDown(db.close);
  final server = FakeProgressServer();
  final app = await FakeAuthApp.start(
    access: jwtFor(owner),
    database: db,
    // The app's clock is the test's fake clock, so backoff and timers agree.
    overrides: [
      localClockProvider.overrideWithValue(
        () => tester.binding.clock.now().toUtc(),
      ),
    ],
  );
  scriptPartIII(app.api);
  server.install(app.api);
  await tester.pumpWidget(app.widget);
  await tester.pumpAndSettle();
  return (app, server, db);
}

Future<void> _openArticle(WidgetTester tester, String number) async {
  appRouter(tester).go(AppRoutes.article(partIIIId(number)));
  await tester.pumpAndSettle();
  await tester.scrollUntilVisible(find.text('Your progress'), 300);
  await tester.pumpAndSettle();
}

/// Lets the first retry's backoff pass; its wake timer drains the queue.
Future<void> _afterBackoff(WidgetTester tester) async {
  await tester.pump(const Duration(seconds: 6));
  await tester.pumpAndSettle();
}

Future<void> _resume(WidgetTester tester) async {
  for (final state in const [
    AppLifecycleState.inactive,
    AppLifecycleState.hidden,
    AppLifecycleState.paused,
    AppLifecycleState.hidden,
    AppLifecycleState.inactive,
    AppLifecycleState.resumed,
  ]) {
    tester.binding.handleAppLifecycleStateChanged(state);
  }
  await tester.pumpAndSettle();
}

void main() {
  testWidgets('opening records "started"; "Mark as complete" is confirmed, '
      'announced once with its XP, and shown as completed', (tester) async {
    final (_, server, _) = await _start(tester);

    await _openArticle(tester, '21A');
    expect(server.received, hasLength(1));
    expect(server.received.single.body, contains('"event_type":"started"'));

    await tester.tap(find.widgetWithText(AppButton, 'Mark as complete'));
    await tester.pumpAndSettle();

    final completed = server.received.last;
    expect(completed.body, contains('"event_type":"completed"'));
    expect(completed.body, contains('"content_id":"${partIIIId('21A')}"'));
    expect(completed.key, isNot(server.received.first.key));
    expect(find.text('Saved. You earned 5 XP.'), findsOneWidget);
    expect(find.byType(AppBadge), findsWidgets);
    expect(find.widgetWithText(AppButton, 'Mark as complete'), findsNothing);
    expect(server.xpTotal, 5);
  });

  testWidgets('offline, a completion is kept on the device and shown as '
      'waiting — then sent once its retry falls due', (tester) async {
    final (_, server, db) = await _start(tester);
    server.offline = true;

    await _openArticle(tester, '21A');
    await tester.tap(find.widgetWithText(AppButton, 'Mark as complete'));
    await tester.pumpAndSettle();

    expect(
      find.text('Marked complete. Saved on this device — waiting to sync.'),
      findsOneWidget,
    );
    expect(await db.watchPendingCount('user-a').first, 2); // started, completed
    expect(server.received, isEmpty);

    server.offline = false;
    await _afterBackoff(tester);

    expect(server.received, hasLength(2));
    expect(await db.watchPendingCount('user-a').first, 0);
    expect(find.widgetWithText(AppButton, 'Mark as complete'), findsNothing);
    expect(server.xpTotal, 5);
  });

  testWidgets('a lost answer is resent with the same key and body; the '
      "server's replay counts nothing twice", (tester) async {
    final (_, server, db) = await _start(tester);
    await _openArticle(tester, '21A');
    server.loseNextAnswer = true;

    await tester.tap(find.widgetWithText(AppButton, 'Mark as complete'));
    await tester.pumpAndSettle();
    expect(await db.watchPendingCount('user-a').first, 1);

    await _afterBackoff(tester);

    final [_, lost, replayed] = server.received;
    expect((replayed.key, replayed.body), (lost.key, lost.body));
    expect(server.xpTotal, 5, reason: 'recorded once');
    expect(await db.watchPendingCount('user-a').first, 0);
    expect(
      find.text('Saved. You earned 5 XP.'),
      findsNothing,
      reason: 'a replay is never announced as new XP',
    );
  });

  testWidgets('signing out warns about unsynced updates; Cancel keeps them, '
      'confirming purges them', (tester) async {
    final (_, server, db) = await _start(tester);
    server.offline = true;
    await _openArticle(tester, '21A');
    await tester.tap(find.widgetWithText(AppButton, 'Mark as complete'));
    await tester.pumpAndSettle();
    await tester.pageBack();
    await tester.pumpAndSettle();

    await tester.tap(find.bySemanticsLabel('Sign out'));
    await tester.pumpAndSettle();
    expect(
      find.textContaining("2 updates on this device haven't synced yet"),
      findsOneWidget,
    );
    await tester.tap(find.widgetWithText(AppButton, 'Cancel'));
    await tester.pumpAndSettle();
    expect(await db.watchPendingCount('user-a').first, 2, reason: 'kept');

    await tester.tap(find.bySemanticsLabel('Sign out'));
    await tester.pumpAndSettle();
    await tester.tap(find.widgetWithText(AppButton, 'Sign out'));
    await tester.pumpAndSettle();

    expect(await db.watchPendingCount('user-a').first, 0);
    expect(server.received, isEmpty, reason: 'nothing was sent meanwhile');
  });

  testWidgets("another user's queued events are never sent under this "
      'session, and stay theirs', (tester) async {
    final db = memoryDatabase();
    addTearDown(db.close);
    await ProgressQueueStore(db).enqueue(
      owner: 'user-a',
      key: ContentKey(ProgressContent.article, partIIIId('12')),
      type: ProgressEventType.completed,
      now: DateTime.utc(2026, 10, 12, 8),
    );

    final (_, server, _) = await _start(tester, owner: 'user-b', database: db);
    await _resume(tester);

    expect(server.received, isEmpty);
    expect(await db.watchPendingCount('user-a').first, 1);
    expect(await db.watchPendingCount('user-b').first, 0);
  });
}
