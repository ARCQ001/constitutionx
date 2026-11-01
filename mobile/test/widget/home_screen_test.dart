// Home — section 4 (module 2), section 24, REQ-CACHE-008; REQ-FE-003,
// REQ-UIX-008, REQ-UIX-012, REQ-A11Y-004, REQ-A11Y-005.
//
// The whole app, signed in as a user with an owner, over the scripted Part III
// Articles, a server-like Progress API and a real in-memory database. Home
// shows only the server's XP and streak, the queue's state, what the user left
// in progress, and the way to each module.

import 'package:constitutionx/core/cache/app_database.dart';
import 'package:constitutionx/core/routing/app_router.dart';
import 'package:constitutionx/features/articles/presentation/article_detail_screen.dart';
import 'package:constitutionx/features/progress/data/progress_queue_store.dart';
import 'package:constitutionx/features/progress/domain/progress.dart';
import 'package:constitutionx/features/quiz/application/quiz_list_controller.dart';
import 'package:constitutionx/features/quiz/presentation/quiz_list_screen.dart';
import 'package:constitutionx/shared/components/app_button.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

import '../support/fake_auth_app.dart';
import '../support/fake_token_store.dart';
import '../support/part_iii_api.dart';
import '../support/progress_api.dart';
import '../support/quiz_support.dart';

Future<(FakeProgressServer, AppDatabase)> _home(
  WidgetTester tester, {
  void Function(FakeProgressServer server)? seed,
  Future<void> Function(ProgressQueueStore store)? queue,
  Brightness brightness = Brightness.light,
  double textScale = 1,
  double width = 412,
}) async {
  tester.platformDispatcher.platformBrightnessTestValue = brightness;
  tester.platformDispatcher.textScaleFactorTestValue = textScale;
  addTearDown(tester.platformDispatcher.clearAllTestValues);
  tester.view
    ..physicalSize = Size(width * 3, 2400 * textScale)
    ..devicePixelRatio = 3;
  addTearDown(tester.view.reset);
  final db = memoryDatabase();
  addTearDown(db.close);
  await queue?.call(ProgressQueueStore(db));
  final server = FakeProgressServer();
  seed?.call(server);
  final app = await FakeAuthApp.start(
    access: jwtFor('user-a'),
    database: db,
    overrides: [
      quizRepositoryProvider.overrideWithValue(ScriptedQuizRepository()),
    ],
  );
  scriptPartIII(app.api);
  server.install(app.api);
  await tester.pumpWidget(app.widget);
  await tester.pumpAndSettle();
  appRouter(tester).go(AppRoutes.home);
  await tester.pumpAndSettle();
  return (server, db);
}

Future<void> _tap(WidgetTester tester, Finder finder) async {
  // Home is a lazy list: a card below the fold is built once scrolled to.
  if (finder.evaluate().isEmpty) {
    await tester.scrollUntilVisible(
      finder,
      300,
      scrollable: find.byType(Scrollable).first,
    );
  }
  await tester.ensureVisible(finder);
  await tester.pumpAndSettle();
  await tester.tap(finder);
  await tester.pumpAndSettle();
}

void _inProgress(FakeProgressServer server) {
  server
    ..status[partIIIId('21A')] = 'in_progress'
    ..status[partIIIId('14')] = 'completed'
    ..xpTotal = 25;
}

Future<void> Function(ProgressQueueStore) _queued({bool failed = false}) =>
    (store) async {
      final event = await store.enqueue(
        owner: 'user-a',
        key: ContentKey(ProgressContent.article, partIIIId('12')),
        type: ProgressEventType.completed,
        now: DateTime.utc(2026, 10, 12, 8),
      );
      if (failed) await store.markFailed(event.rowId, 'notFound');
    };

void main() {
  testWidgets("the server's XP and streak, and what was left in progress — "
      'nothing else', (tester) async {
    await _home(tester, seed: _inProgress);

    expect(find.bySemanticsLabel('25 XP earned'), findsOneWidget);
    expect(find.bySemanticsLabel('1 day streak'), findsOneWidget);
    expect(find.text('Continue learning'), findsOneWidget);
    expect(find.textContaining('21A'), findsWidgets);
    for (final invented in const ['Level', 'Achievement', 'Recommended']) {
      expect(find.textContaining(invented), findsNothing, reason: invented);
    }

    await _tap(tester, find.textContaining('21A').first);
    expect(find.byType(ArticleDetailScreen), findsOneWidget);
  });

  testWidgets('with nothing in progress there is no "Continue learning"', (
    tester,
  ) async {
    await _home(tester);

    expect(find.bySemanticsLabel('0 XP earned'), findsOneWidget);
    expect(find.text('Continue learning'), findsNothing);
    await tester.scrollUntilVisible(
      find.text('Explore'),
      300,
      scrollable: find.byType(Scrollable).first,
    );
    expect(find.text('Explore'), findsOneWidget);
    expect(find.text('Continue learning'), findsNothing);
  });

  testWidgets(
    'Explore opens each module in its tab, and Home keeps its place',
    (tester) async {
      await _home(tester, seed: _inProgress);

      await _tap(tester, find.text('Check what you know'));
      expect(find.byType(QuizListScreen), findsOneWidget);
      expect(find.text('No quizzes yet'), findsOneWidget);

      await _tap(
        tester,
        find.descendant(
          of: find.byType(NavigationBar),
          matching: find.text('Home'),
        ),
      );
      // Home kept its scroll position, so the summary is above the fold.
      expect(find.text('Check what you know'), findsOneWidget);
      await tester.scrollUntilVisible(
        find.bySemanticsLabel('25 XP earned'),
        -300,
      );
      expect(find.bySemanticsLabel('25 XP earned'), findsOneWidget);
      expect(appRouter(tester).state.uri.path, AppRoutes.home);
    },
  );

  testWidgets('updates waiting on the device are counted, and "Sync now" '
      'sends them', (tester) async {
    late FakeProgressServer server;
    (server, _) = await _home(
      tester,
      seed: (s) => s.offline = true,
      queue: _queued(),
    );

    expect(
      find.text('1 update saved on this device, waiting to sync.'),
      findsOneWidget,
    );
    expect(server.received, isEmpty);

    server.offline = false;
    await _tap(tester, find.widgetWithText(AppButton, 'Sync now'));

    expect(server.received, hasLength(1));
    expect(find.text('Syncing'), findsNothing);
  });

  testWidgets('an update that could not be saved is discarded only after '
      'asking', (tester) async {
    final (server, db) = await _home(tester, queue: _queued(failed: true));

    expect(find.textContaining("1 update couldn't be saved"), findsOneWidget);

    await _tap(tester, find.widgetWithText(AppButton, 'Discard'));
    expect(find.text('Discard 1 update?'), findsOneWidget);
    await _tap(tester, find.text('Keep'));
    expect(await db.watchPendingCount('user-a').first, 1);

    await _tap(tester, find.widgetWithText(AppButton, 'Discard'));
    await _tap(
      tester,
      find.descendant(
        of: find.byType(Dialog),
        matching: find.widgetWithText(AppButton, 'Discard'),
      ),
    );
    expect(await db.watchPendingCount('user-a').first, 0);
    expect(server.received, isEmpty, reason: 'discarded, never sent');
  });

  for (final brightness in Brightness.values) {
    testWidgets('${brightness.name}: Home meets the touch-target, labelling '
        'and contrast guidelines', (tester) async {
      final handle = tester.ensureSemantics();
      await _home(tester, seed: _inProgress, brightness: brightness);

      await expectLater(tester, meetsGuideline(androidTapTargetGuideline));
      await expectLater(tester, meetsGuideline(labeledTapTargetGuideline));
      await expectLater(tester, meetsGuideline(textContrastGuideline));
      handle.dispose();
    });
  }

  testWidgets('at 200% text on a 320 dp phone Home fits', (tester) async {
    await _home(
      tester,
      seed: _inProgress,
      queue: _queued(failed: true),
      textScale: 2,
      width: 320,
    );

    await tester.scrollUntilVisible(
      find.text('Continue learning'),
      300,
      scrollable: find.byType(Scrollable).first,
    );
    expect(find.text('Continue learning'), findsOneWidget);
    expect(tester.takeException(), isNull);
  });
}
