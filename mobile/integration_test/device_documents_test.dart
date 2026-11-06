// Physical-device flows, part 2: app restart → video resume; signed-link expiry → authorised
// refresh; a scanned PDF through the system picker → OCR → cited answer → deletion → the saved
// answer marks its source unavailable; a refusal state. Built as a profile APK with
// `-t integration_test/device_documents_test.dart`, installed with `adb install -r` (data kept)
// and launched with `am start`; never run with `flutter drive` (it uninstalls).
//
// The one step a person must do: in the system file picker, choose
// `Download/cx-synthetic-scanned-notes.pdf` (synthetic test document). The test waits for it.
// Results go to logcat as `CX_REPORT2`.

import 'dart:convert';
import 'dart:io';

import 'package:constitutionx/main.dart' as app;
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:integration_test/integration_test.dart';
import 'package:video_player/video_player.dart';

late final IntegrationTestWidgetsFlutterBinding _binding;

class _RealHttp extends HttpOverrides {}

final _report = <String, Object?>{};
const scannedPdf = 'cx-synthetic-scanned-notes.pdf';

/// Seconds the demo API's signed links live during this run (set on the laptop).
const linkTtlSeconds = int.fromEnvironment('CX_LINK_TTL', defaultValue: 60);

/// `reopen`: only reopen the saved conversation (its document already deleted) and the
/// refusal state — no upload, so no file-picker step.
const stage = String.fromEnvironment('CX_STAGE');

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

Future<void> _scrollTo(WidgetTester tester, Finder finder) async {
  for (var i = 0; i < 15; i++) {
    await tester.pump(const Duration(milliseconds: 200));
    if (finder.hitTestable().evaluate().isNotEmpty) return;
    final scrollable = find.byType(Scrollable).hitTestable();
    if (scrollable.evaluate().isEmpty) continue;
    await tester.drag(scrollable.first, const Offset(0, -400));
    await tester.pumpAndSettle();
  }
  throw TestFailure('Could not scroll to $finder');
}

Finder _tab(String label) =>
    find.descendant(of: find.byType(NavigationBar), matching: find.text(label));

void _note(String key, Object? value) {
  _report[key] = value;
  debugPrint('CX_STEP $key: $value');
}

Future<void> _back(WidgetTester tester) async {
  await tester.binding.handlePopRoute();
  await tester.pumpAndSettle();
}

void main() {
  _binding = IntegrationTestWidgetsFlutterBinding.ensureInitialized();
  HttpOverrides.global = _RealHttp();

  testWidgets('device flows, part 2', (tester) async {
    await app.main();
    await _until(tester, find.textContaining('Article 12'));
    await tester.tap(_tab('Home'));
    await tester.pumpAndSettle();
    if (stage == 'captions') {
      await _captions(tester);
      debugPrint('CX_REPORT2 ${jsonEncode(_report)}');
      return;
    }
    if (stage == 'reopen') {
      await _scrollTo(tester, find.text('AI Teacher'));
      await tester.tap(find.text('AI Teacher'));
      await _until(tester, find.byTooltip('Conversations'));
      await tester.pumpAndSettle();
      await _reopenAndRefuse(tester);
      debugPrint('CX_REPORT2 ${jsonEncode(_report)}');
      return;
    }

    // ---- 1. App restart → resume (this run is a fresh process after part 1 left the video)
    await _scrollTo(tester, find.text('Videos'));
    await tester.tap(find.text('Videos'));
    final fixture = find.text('Synthetic test video (fixture)');
    await _until(tester, fixture);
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
    final offered = resume.evaluate().isNotEmpty;
    final dialog = find.textContaining('You stopped at');
    _note(
      'restart_resume',
      offered
          ? 'offered after restart: ${(tester.widget<Text>(dialog).data)}'
          : 'not offered',
    );
    if (offered) await tester.tap(resume);
    await _until(tester, pause, timeout: const Duration(seconds: 30));

    // ---- 2. Signed link expiry during the session → authorised refresh
    await tester.pump(const Duration(seconds: 3));
    await tester.tap(pause);
    _note('expiry_wait_s', linkTtlSeconds + 10);
    await tester.pump(Duration(seconds: linkTtlSeconds + 10));
    // Seek to the start: ExoPlayer keeps no back buffer, so the first segment is fetched
    // again with the now-expired link; the player must ask the API for a fresh one.
    final bar = find.byType(Slider);
    final box = tester.getRect(bar);
    await tester.tapAt(Offset(box.left + 2, box.center.dy));
    await tester.pump(const Duration(seconds: 2));
    if (find.byTooltip('Play').evaluate().isNotEmpty) {
      await tester.tap(find.byTooltip('Play'));
    }
    final failed = find.text('This video could not be played.');
    final watch = Stopwatch()..start();
    var recovered = false;
    while (watch.elapsed < const Duration(seconds: 30)) {
      await tester.pump(const Duration(milliseconds: 250));
      if (failed.evaluate().isNotEmpty) break;
      final slider = tester.widgetList<Slider>(find.byType(Slider));
      if (slider.isNotEmpty &&
          slider.first.value >= 3 &&
          pause.evaluate().isNotEmpty) {
        recovered = true;
        break;
      }
    }
    _note(
      'expiry_recovery',
      recovered
          ? 'playing again ${watch.elapsedMilliseconds} ms after the seek'
          : failed.evaluate().isNotEmpty
          ? 'error shown: could not be played'
          : 'not recovered within 30 s',
    );
    if (pause.evaluate().isNotEmpty) await tester.tap(pause);
    await _back(tester); // player → list
    await _back(tester); // list → Home

    // ---- 3. Scanned PDF: system picker → upload → OCR → ready
    await _scrollTo(tester, find.text('AI Teacher'));
    await tester.tap(find.text('AI Teacher'));
    await _until(tester, find.byTooltip('My documents'));
    await tester
        .pumpAndSettle(); // let the page finish sliding in before tapping
    await tester.tap(find.byTooltip('My documents'));
    await _until(tester, find.text('Upload PDF'));
    await tester.pumpAndSettle();
    final row = find.text(scannedPdf);
    if (row.evaluate().isEmpty) {
      debugPrint('CX_ACTION In the file picker, choose Download/$scannedPdf');
      final confirm = find.text('Send this PDF for processing?');
      final named = find.descendant(
        of: find.byType(AlertDialog),
        matching: find.text(scannedPdf),
      );
      // 1) Pick, then CANCEL: nothing may be sent.
      debugPrint(
        'CX_ACTION Pick 1 of 2: choose Download/$scannedPdf (the test will cancel)',
      );
      await tester.tap(find.text('Upload PDF'));
      await _until(tester, confirm, timeout: const Duration(minutes: 15));
      _note(
        'confirmation_1',
        named.evaluate().isNotEmpty
            ? 'named $scannedPdf'
            : 'named another file',
      );
      await tester.tap(find.text('Cancel'));
      await tester.pump(const Duration(seconds: 3));
      _note('cancel_sent_nothing', row.evaluate().isEmpty);
      // 2) Pick again, then SEND — only if the dialog names the fixture.
      debugPrint(
        'CX_ACTION Pick 2 of 2: choose Download/$scannedPdf again (the test will send)',
      );
      await tester.pumpAndSettle();
      await tester.tap(find.text('Upload PDF'));
      await _until(tester, confirm, timeout: const Duration(minutes: 15));
      if (named.evaluate().isEmpty) {
        await tester.tap(find.text('Cancel'));
        throw TestFailure(
          'A file other than the fixture was chosen; nothing sent',
        );
      }
      _note('confirmation_2', 'named $scannedPdf');
      await tester.tap(find.text('Send'));
      await _until(tester, row, timeout: const Duration(minutes: 1));
      _note('picker', 'cancelled once, then confirmed the fixture');
    } else {
      _note('picker', 'already uploaded earlier');
    }
    final ready = find.text('Ready');
    final failedDoc = find.text('Failed');
    final ocr = Stopwatch()..start();
    await _until(
      tester,
      find.byWidgetPredicate(
        (_) => ready.evaluate().isNotEmpty || failedDoc.evaluate().isNotEmpty,
      ),
      timeout: const Duration(minutes: 3),
    );
    final detail = find.textContaining('read by OCR');
    _note(
      'scanned_document',
      ready.evaluate().isNotEmpty
          ? 'Ready after ${ocr.elapsedMilliseconds} ms; '
                '${detail.evaluate().isEmpty ? 'no OCR note' : tester.widget<Text>(detail.first).data}'
          : 'Failed',
    );
    if (ready.evaluate().isEmpty) throw TestFailure('The scanned PDF failed');
    await tester.tap(find.byType(Checkbox).first);
    await tester.pump();
    await _back(tester); // documents → chat

    // ---- 4. Question about the scanned notes → cited answer from the document
    tester.widget<TextField>(find.byType(TextField)).controller!.text =
        'What do my notes say about untouchability?';
    await tester.pump();
    final ask = Stopwatch()..start();
    await tester.tap(find.byTooltip('Send'));
    final docCitation = find.textContaining('$scannedPdf ·');
    final refusal = find.textContaining("couldn't");
    await _until(
      tester,
      find.byWidgetPredicate(
        (_) =>
            docCitation.evaluate().isNotEmpty || refusal.evaluate().isNotEmpty,
      ),
      timeout: const Duration(seconds: 60),
    );
    _note(
      'scanned_answer',
      docCitation.evaluate().isNotEmpty
          ? 'cited "${tester.widget<Text>(docCitation.first).data}" '
                'after ${ask.elapsedMilliseconds} ms; '
                'Article cited: ${find.textContaining('Article 17 ·').evaluate().isNotEmpty}'
          : 'refused after ${ask.elapsedMilliseconds} ms',
    );

    // ---- 5. Delete the document → the saved answer marks its source unavailable
    await tester.pumpAndSettle();
    await tester.tap(find.byTooltip('My documents'));
    await _until(tester, row);
    await tester.pumpAndSettle();
    await tester.tap(find.byTooltip('Delete $scannedPdf'));
    await _until(tester, find.text('Delete'));
    await tester.tap(find.text('Delete'));
    await tester.pumpAndSettle();
    await tester.pump(const Duration(seconds: 2));
    _note('document_deleted', row.evaluate().isEmpty);
    await _back(tester); // documents → chat
    await _reopenAndRefuse(tester);

    _binding.reportData = {..._report};
    debugPrint('CX_REPORT2 ${jsonEncode(_report)}');
  });
}

Future<void> _reopenAndRefuse(WidgetTester tester) async {
  await tester.tap(find.byTooltip('Conversations'));
  final saved = find.text('What do my notes say about untouchability?');
  // The same words may also be on screen in the chat behind the sheet: tap the sheet's item.
  final item = find.descendant(of: find.byType(ListTile), matching: saved);
  await _until(tester, item);
  await tester.pumpAndSettle();
  await tester.tap(item.first);
  final gone = find.textContaining('no longer available');
  await _until(tester, gone, timeout: const Duration(seconds: 20));
  _note(
    'deleted_source_message',
    'shown: ${gone.evaluate().length} element(s) mention "no longer available"',
  );

  // ---- 6. A refusal state: an off-topic question gets the honest refusal
  await tester.tap(find.byTooltip('Conversations'));
  await _until(tester, find.text('New conversation'));
  await tester.tap(find.text('New conversation'));
  await _until(tester, find.text('Ask about the Constitution'));
  tester.widget<TextField>(find.byType(TextField)).controller!.text =
      'How do I bake a chocolate cake?';
  await tester.pump();
  final off = Stopwatch()..start();
  await tester.tap(find.byTooltip('Send'));
  await _until(
    tester,
    find.textContaining('enough source material'),
    timeout: const Duration(seconds: 30),
  );
  _note('refusal_state', 'refusal shown after ${off.elapsedMilliseconds} ms');
}

/// Captions on the video and a transcript line that seeks (REQ-VID-017/018).
Future<void> _captions(WidgetTester tester) async {
  await _scrollTo(tester, find.text('Videos'));
  await tester.tap(find.text('Videos'));
  final fixture = find.text('Synthetic test video (fixture)');
  await _until(tester, fixture);
  await tester.tap(fixture.first);
  final resume = find.text('Start over');
  final pause = find.byTooltip('Pause');
  await _until(
    tester,
    find.byWidgetPredicate(
      (_) => resume.evaluate().isNotEmpty || pause.evaluate().isNotEmpty,
    ),
    timeout: const Duration(seconds: 30),
  );
  if (resume.evaluate().isNotEmpty) await tester.tap(resume);
  await _until(tester, pause, timeout: const Duration(seconds: 30));
  await _until(
    tester,
    find.text('Transcript'),
    timeout: const Duration(seconds: 20),
  );
  _note(
    'transcript_lines',
    find.textContaining('Synthetic caption').evaluate().length,
  );
  final toggle = find.byTooltip('Turn captions off');
  await _until(tester, toggle);
  final shown = find.byWidgetPredicate(
    (w) => w is ClosedCaption && (w.text ?? '').startsWith('Synthetic caption'),
  );
  final watch = Stopwatch()..start();
  await _until(tester, shown, timeout: const Duration(seconds: 15));
  _note(
    'caption_overlay',
    'showing "${(tester.widget<ClosedCaption>(shown.first)).text}" '
        'after ${watch.elapsedMilliseconds} ms',
  );
  await tester.tap(toggle);
  await tester.pump(const Duration(milliseconds: 500));
  _note('captions_toggle_off', shown.evaluate().isEmpty);
  await tester.tap(find.byTooltip('Turn captions on'));
  // Tap the third transcript line (starts at 0:18) and check the player moved there.
  final line = find.bySemanticsLabel(RegExp('^At 0:18:'));
  await _scrollTo(tester, line);
  await tester.tap(line.first);
  await tester.pump(const Duration(seconds: 2));
  final slider = tester.widget<Slider>(find.byType(Slider));
  _note(
    'transcript_seek',
    'position after tap: ${slider.value.round()} s (line at 18 s)',
  );
  await tester.tap(find.byTooltip('Pause'), warnIfMissed: false);
}
