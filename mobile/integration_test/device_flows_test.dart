// Physical-device flows against the real local backend. Built as a profile APK with
// `-t integration_test/device_flows_test.dart`, installed with `adb install -r` (data kept)
// and launched with `am start`; never run with `flutter drive`, which uninstalls the app.
//
// Uses the app's real entry point, the session already stored on the phone (the designated
// synthetic account; no credentials are typed) and real network calls through
// `adb reverse`. It creates normal progress only through the UI (completing one Article)
// and records what it observed and how long it took in `binding.reportData`. Modules with
// no approved content, or switched off, are checked for their honest empty/error state.

import 'dart:convert';
import 'dart:io';

import 'package:constitutionx/main.dart' as app;
import 'package:flutter/material.dart';
import 'package:constitutionx/core/routing/app_router.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:go_router/go_router.dart';
import 'package:integration_test/integration_test.dart';

late final IntegrationTestWidgetsFlutterBinding _binding;

/// The platform's own HTTP client (HttpOverrides' default behaviour).
class _RealHttp extends HttpOverrides {}

final _report = <String, Object?>{};

Future<Duration> _until(
  WidgetTester tester,
  Finder finder, {
  Duration timeout = const Duration(seconds: 20),
}) async {
  final watch = Stopwatch()..start();
  while (watch.elapsed < timeout) {
    await tester.pump(const Duration(milliseconds: 100));
    if (finder.evaluate().isNotEmpty) return watch.elapsed;
  }
  throw TestFailure('Timed out waiting for $finder');
}

/// Drags the scrollable on screen until [finder] is visible (bounded, no silent pass).
Future<void> _scrollTo(
  WidgetTester tester,
  Finder finder, {
  double step = -400,
}) async {
  for (var i = 0; i < 15; i++) {
    await tester.pump(const Duration(milliseconds: 200));
    if (finder.hitTestable().evaluate().isNotEmpty) return;
    final scrollable = find.byType(Scrollable).hitTestable();
    if (scrollable.evaluate().isEmpty) continue;
    await tester.drag(scrollable.first, Offset(0, step));
    await tester.pumpAndSettle();
  }
  throw TestFailure('Could not scroll to $finder');
}

/// Taps Pause when the player is playing (after a seek it may be buffering, showing Play).
Future<void> _pauseIfPlaying(WidgetTester tester) async {
  final pause = find.byTooltip('Pause');
  if (pause.evaluate().isNotEmpty) await tester.tap(pause);
  await tester.pump(const Duration(milliseconds: 300));
}

Finder _tab(String label) =>
    find.descendant(of: find.byType(NavigationBar), matching: find.text(label));

int? _xp() {
  final match = find.bySemanticsLabel(RegExp(r'^\d+ XP earned$'));
  if (match.evaluate().isEmpty) return null;
  final label = match.evaluate().first.widget is Semantics
      ? (match.evaluate().first.widget as Semantics).properties.label
      : null;
  return label == null ? null : int.tryParse(label.split(' ').first);
}

Future<int?> _homeXp(WidgetTester tester) async {
  await tester.tap(_tab('Home'));
  await _until(tester, find.bySemanticsLabel(RegExp(r'^\d+ XP earned$')));
  await tester.pump(const Duration(milliseconds: 500));
  return _xp();
}

void main() {
  // Must come first: otherwise testWidgets installs the automated test binding, which fakes
  // time and stubs every HTTP request.
  _binding = IntegrationTestWidgetsFlutterBinding.ensureInitialized();
  // The integration binding still installs a global HTTP stub; these flows must reach the
  // real backend.
  HttpOverrides.global = _RealHttp();

  testWidgets('device flows on the real backend', (tester) async {
    await app.main();
    _report['articles_list_first_paint_ms'] = (await _until(
      tester,
      find.textContaining('Article 12'),
    )).inMilliseconds;

    // ---- Home: XP before
    final before = await _homeXp(tester);
    _report['xp_before'] = before;

    // ---- Articles: scroll performance and one completion through the UI
    await tester.tap(_tab('Articles'));
    await _until(tester, find.textContaining('Article 12'));
    await _binding.watchPerformance(() async {
      for (var i = 0; i < 4; i++) {
        await tester.fling(
          find.byType(Scrollable).first,
          const Offset(0, -900),
          2500,
        );
        await tester.pumpAndSettle();
      }
      for (var i = 0; i < 4; i++) {
        await tester.fling(
          find.byType(Scrollable).first,
          const Offset(0, 900),
          2500,
        );
        await tester.pumpAndSettle();
      }
    }, reportKey: 'articles_scroll_frames');
    final target = find.textContaining('Protection against arrest');
    await _scrollTo(tester, target);
    final open = Stopwatch()..start();
    await tester.tap(target);
    await _until(tester, find.textContaining('No person who is arrested'));
    _report['article_detail_open_ms'] = open.elapsedMilliseconds;
    final complete = find.text('Mark as complete');
    final done = find.bySemanticsLabel(RegExp('You have completed this'));
    for (var i = 0; i < 15; i++) {
      await tester.pump(const Duration(milliseconds: 200));
      if (complete.hitTestable().evaluate().isNotEmpty ||
          done.evaluate().isNotEmpty) {
        break;
      }
      await tester.drag(
        find.byType(Scrollable).hitTestable().first,
        const Offset(0, -400),
      );
      await tester.pumpAndSettle();
    }
    if (complete.hitTestable().evaluate().isNotEmpty) {
      await tester.tap(complete);
      final saved = await _until(tester, done);
      _report['article_22_completion'] =
          'completed via UI in ${saved.inMilliseconds} ms';
    } else if (done.evaluate().isNotEmpty) {
      _report['article_22_completion'] = 'already completed (badge shown)';
    } else {
      throw TestFailure(
        'Neither "Mark as complete" nor the completed badge was shown',
      );
    }
    await tester.pageBack();
    await tester.pumpAndSettle();

    // ---- Home: XP after
    final after = await _homeXp(tester);
    _report['xp_after'] = after;

    // ---- Learn and Quizzes: nothing approved yet, so their empty states
    await tester.tap(_tab('Learn'));
    _report['learn_state'] = find.text('No modules yet').evaluate().isNotEmpty
        ? 'empty state'
        : 'other';
    await _until(tester, find.text('No modules yet'));
    _report['learn_state'] = 'empty state: No modules yet';
    await tester.tap(_tab('Quizzes'));
    await _until(tester, find.text('No quizzes yet'));
    _report['quiz_state'] = 'empty state: No quizzes yet';

    // ---- Role Play: no reviewed scenario is served
    await tester.tap(_tab('Home'));
    await _until(tester, find.text('Role Play'));
    await _scrollTo(tester, find.text('Role Play'));
    await tester.tap(find.text('Role Play'));
    await _until(tester, find.text('No scenarios yet'));
    _report['role_play_state'] = 'empty state: No scenarios yet';
    await tester.pageBack();
    await tester.pumpAndSettle();

    // ---- Scenario Engine: no reviewed scenario is served
    await _scrollTo(tester, find.text('Real-life scenarios'));
    await tester.tap(find.text('Real-life scenarios'));
    await _until(tester, find.text('No scenarios yet'));
    _report['scenario_state'] = 'empty state: No scenarios yet';
    // Scenarios replace Home inside its tab, so go back to Home through the router.
    GoRouter.of(
      tester.element(find.text('No scenarios yet')),
    ).go(AppRoutes.home);
    await tester.pumpAndSettle();
    await _until(tester, find.text('Role Play'));

    // ---- AI Teacher (switched on in the local dev configuration only): a public question,
    // a cited answer from live Gemini + local Chroma, then the saved conversation reopened.
    await _scrollTo(tester, find.text('AI Teacher'));
    await tester.tap(find.text('AI Teacher'));
    await _until(tester, find.text('Ask about the Constitution'));
    // On a device the real keyboard is attached, so set the field's text as typing would.
    tester.widget<TextField>(find.byType(TextField)).controller!.text =
        'What does Article 21 protect?';
    await tester.pump();
    final ask = Stopwatch()..start();
    await tester.tap(find.byTooltip('Send'));
    final cited = find.textContaining('Article 21 ·');
    final refused = find.textContaining('temporarily unavailable');
    await _until(
      tester,
      find.byWidgetPredicate(
        (_) => cited.evaluate().isNotEmpty || refused.evaluate().isNotEmpty,
      ),
      timeout: const Duration(seconds: 60),
    );
    if (cited.evaluate().isEmpty) {
      throw TestFailure('AI Teacher showed no cited answer (unavailable)');
    }
    _report['ai_teacher_answer'] =
        'cited Article 21 after ${ask.elapsedMilliseconds} ms';
    await tester.tap(find.byTooltip('Conversations'));
    await _until(tester, find.text('New conversation'));
    await tester.tap(find.text('New conversation'));
    await _until(tester, find.text('Ask about the Constitution'));
    await tester.tap(find.byTooltip('Conversations'));
    final saved = find.text('What does Article 21 protect?');
    await _until(tester, saved);
    final reopen = Stopwatch()..start();
    await tester.tap(saved.first);
    await _until(tester, cited);
    _report['ai_teacher_saved_conversation'] =
        'reopened with its citation in ${reopen.elapsedMilliseconds} ms';
    await tester.tap(find.byTooltip('My documents'));
    await _until(tester, find.widgetWithText(AppBar, 'My documents'));
    await tester.pump(const Duration(seconds: 2));
    _report['ai_documents_state'] = refused.evaluate().isEmpty
        ? 'documents screen loaded (upload needs the system picker: manual step)'
        : 'unavailable';
    // Android system back, twice: documents → chat → Home.
    await tester.binding.handlePopRoute();
    await tester.pumpAndSettle();
    await tester.binding.handlePopRoute();
    await tester.pumpAndSettle();

    // ---- Videos (local media; synthetic fixture): poster -> play -> seek -> resume
    await _scrollTo(tester, find.text('Videos'));
    await tester.tap(find.text('Videos'));
    final fixture = find.text('Synthetic test video (fixture)');
    await _until(tester, fixture);
    Future<void> openFixture() async {
      await tester.tap(fixture.first);
      final resume = find.text('Resume');
      final pause = find.byTooltip('Pause');
      await _until(
        tester,
        find.byWidgetPredicate(
          (_) => resume.evaluate().isNotEmpty || pause.evaluate().isNotEmpty,
        ),
        timeout: const Duration(seconds: 30),
      );
      if (resume.evaluate().isNotEmpty) {
        _report['video_resume_offered'] = true;
        final stopped = find.textContaining('You stopped at');
        if (stopped.evaluate().isNotEmpty) {
          _report['video_resume_text'] = tester.widget<Text>(stopped).data;
        }
        await tester.tap(resume);
        await _until(tester, pause, timeout: const Duration(seconds: 30));
      }
    }

    final firstFrame = Stopwatch()..start();
    await openFixture();
    _report['video_start_ms'] = firstFrame.elapsedMilliseconds;
    // Play a few seconds, seek forward to ~92 %, then BACK to ~75 % (a legitimate
    // backward seek): the saved resume point must be the later report (~0:34), not the
    // furthest point reached (~0:41).
    await tester.pump(const Duration(seconds: 6));
    final bar = find.byType(Slider);
    final box = tester.getRect(bar);
    await tester.tapAt(Offset(box.left + box.width * 0.92, box.center.dy));
    await tester.pump(const Duration(seconds: 2));
    await tester.tapAt(Offset(box.left + box.width * 0.75, box.center.dy));
    await tester.pump(const Duration(seconds: 1));
    await _pauseIfPlaying(tester);
    await tester.pump(const Duration(milliseconds: 500));
    _report['video_position_at_pause_s'] = tester
        .widget<Slider>(find.byType(Slider))
        .value
        .round();
    await tester.pump(const Duration(seconds: 2));
    await tester.binding
        .handlePopRoute(); // leave the player: progress is reported
    await tester.pumpAndSettle();
    await tester.pump(const Duration(seconds: 2));
    await openFixture(); // past 30 s now: "Resume / Start over"
    _report['video_flow'] =
        'played, seeked to ~92 % then back to ~75 %, left, reopened; resume offered: '
        '${_report['video_resume_offered'] ?? false}';
    await _pauseIfPlaying(tester);
    await tester.binding.handlePopRoute(); // player -> list
    await tester.pumpAndSettle();
    await tester.binding.handlePopRoute(); // list -> Home
    await tester.pumpAndSettle();

    // ---- Duplicate submission: a double tap on "Mark as complete" awards XP once
    final xpBeforeDouble = await _homeXp(tester);
    await tester.tap(_tab('Articles'));
    final freedom = find.textContaining('Freedom of conscience');
    // The Articles tab keeps its scroll position (it was left at Article 22).
    await _until(tester, find.byType(Scrollable));
    await _scrollTo(tester, freedom);
    await tester.tap(freedom);
    await _until(tester, find.textContaining('Subject to public order'));
    final mark = find.text('Mark as complete');
    final badge = find.bySemanticsLabel(RegExp('You have completed this'));
    for (var i = 0; i < 15; i++) {
      await tester.pump(const Duration(milliseconds: 200));
      if (mark.hitTestable().evaluate().isNotEmpty ||
          badge.evaluate().isNotEmpty) {
        break;
      }
      await tester.drag(
        find.byType(Scrollable).hitTestable().first,
        const Offset(0, -400),
      );
      await tester.pumpAndSettle();
    }
    if (mark.hitTestable().evaluate().isNotEmpty) {
      await tester.tap(mark, warnIfMissed: false);
      await tester.tap(
        mark,
        warnIfMissed: false,
      ); // the second tap of a double tap
      await _until(tester, badge);
      await tester.pageBack();
      await tester.pumpAndSettle();
      final xpAfterDouble = await _homeXp(tester);
      _report['double_tap_completion'] =
          'XP $xpBeforeDouble -> $xpAfterDouble (expected +5 once)';
    } else {
      _report['double_tap_completion'] =
          'Article 25 was already completed; not repeated';
      await tester.pageBack();
      await tester.pumpAndSettle();
    }

    // ---- Profile: Download my data (saved to Downloads; checked on the laptop with adb)
    await tester.tap(_tab('Profile'));
    final download = find.text('Download my data');
    await _until(tester, download);
    await _scrollTo(tester, download);
    final exportWatch = Stopwatch()..start();
    await tester.tap(download);
    final savedNote = find.textContaining('Your data was saved to');
    final daily = find.textContaining('once a day');
    await _until(
      tester,
      find.byWidgetPredicate(
        (_) => savedNote.evaluate().isNotEmpty || daily.evaluate().isNotEmpty,
      ),
      timeout: const Duration(seconds: 30),
    );
    _report['export'] = savedNote.evaluate().isNotEmpty
        ? '${tester.widget<Text>(savedNote).data} (${exportWatch.elapsedMilliseconds} ms)'
        : 'daily limit message shown';

    _binding.reportData = {..._report, ...?_binding.reportData};
    // Read from logcat when run without flutter drive (no uninstall step anywhere).
    debugPrint('CX_REPORT ${jsonEncode(_report)}');
    debugPrint(
      'CX_FRAMES ${jsonEncode(_binding.reportData?['articles_scroll_frames'])}',
    );
  });
}
