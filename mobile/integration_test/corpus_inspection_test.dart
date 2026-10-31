// Full-corpus inspection of the Learn → Constitution screens on the Android emulator, against
// the isolated test backend only (a fixture database where every entry is verified by the
// TEST FIXTURE user, never the demo). Run with
// `flutter test integration_test/corpus_inspection_test.dart -d emulator-5554
//  --dart-define=API_BASE_URL=http://127.0.0.1:8002 --dart-define=APP_ENV=development`
// after `adb reverse tcp:8002 tcp:8002`; never with `flutter drive`.
//
// The run creates a throwaway account through the real Create account form (random address
// and password, generated here and never written anywhere), then:
// - opens every served outline entry by its route and checks that the text block shows the
//   loaded official text, that an entry with an explanation gets one and that an omitted
//   Article says no explanation is written;
// - collects every Flutter error (overflow included) per entry instead of stopping;
// - walks the hub and the four section lists, the 11 structured layouts (also "As extracted")
//   and the long tables, at text scale 1.0 and 2.0 (narrow widths: widget tests);
// - checks back navigation restores a section list's scroll position.
// `CX_SHOT <name>` asks the laptop to take a screenshot; `CX_REPORT` closes the run.

import 'dart:math' as math;

import 'package:constitutionx/core/routing/app_router.dart';
import 'package:constitutionx/features/constitution/application/constitution_controllers.dart';
import 'package:constitutionx/features/constitution/data/constitution_repository.dart';
import 'package:constitutionx/features/constitution/domain/constitution.dart';
import 'package:constitutionx/features/constitution/presentation/constitution_sections.dart';
import 'package:constitutionx/features/constitution/presentation/constitution_text_view.dart';
import 'package:constitutionx/features/constitution/presentation/reader_screen.dart';
import 'package:constitutionx/main.dart' as app;
import 'package:constitutionx/shared/components/app_button.dart';
import 'package:constitutionx/shared/components/app_text_field.dart';
import 'package:constitutionx/shared/models/view_state.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:go_router/go_router.dart';
import 'package:integration_test/integration_test.dart';

late final IntegrationTestWidgetsFlutterBinding _binding;

/// Screens and screenshots only: the corpus walk is skipped (a second, visual pass).
const _shotsOnly = bool.fromEnvironment('CX_SHOTS_ONLY');

/// How long a screen is held still for the laptop's screenshot (the console
/// that carries `CX_SHOT` lags behind the device).
const _shotHoldMs = int.fromEnvironment('CX_SHOT_HOLD_MS', defaultValue: 4000);

final _errors = <String, List<String>>{};
String _context = 'start';
final _results = <String, String>{};

void _log(String line) => debugPrint(line);

Future<void> _pumpFor(WidgetTester tester, Duration total) async {
  final end = DateTime.now().add(total);
  while (DateTime.now().isBefore(end)) {
    await tester.pump(const Duration(milliseconds: 100));
  }
}

Future<void> _until(
  WidgetTester tester,
  bool Function() done,
  String what, {
  Duration timeout = const Duration(seconds: 25),
}) async {
  final watch = Stopwatch()..start();
  while (watch.elapsed < timeout) {
    await tester.pump(const Duration(milliseconds: 100));
    if (done()) return;
  }
  throw TestFailure('Timed out waiting for $what');
}

Future<void> _shot(WidgetTester tester, String name) async {
  await _pumpFor(tester, const Duration(milliseconds: 600));
  _log('CX_SHOT $name');
  // the laptop takes the screenshot while the frame stays still
  await _pumpFor(tester, const Duration(milliseconds: _shotHoldMs));
}

ProviderContainer _container(WidgetTester tester) =>
    ProviderScope.containerOf(tester.element(find.byType(Navigator).first));

GoRouter _router(WidgetTester tester) =>
    GoRouter.of(tester.element(find.byType(Navigator).first));

Future<void> _scrollBy(WidgetTester tester, double dy) async {
  final scrollable = find.byType(Scrollable).hitTestable();
  if (scrollable.evaluate().isEmpty) return;
  await tester.drag(scrollable.first, Offset(0, -dy));
  await _pumpFor(tester, const Duration(milliseconds: 500));
}

Future<String> _register(WidgetTester tester) async {
  final signIn = find.widgetWithText(AppButton, 'Sign in');
  final shell = find.byType(NavigationBar);
  await _until(
    tester,
    () => signIn.evaluate().isNotEmpty || shell.evaluate().isNotEmpty,
    'the first screen',
    timeout: const Duration(seconds: 40),
  );
  if (shell.evaluate().isNotEmpty) return 'a session was already stored';
  _router(tester).go(AppRoutes.register);
  final create = find.widgetWithText(AppButton, 'Create account');
  await _until(tester, () => create.evaluate().isNotEmpty, 'Create account');
  final random = math.Random.secure();
  String token(int n) => List.generate(
    n,
    (_) => 'abcdefghjkmnpqrstuvwxyz23456789'[random.nextInt(31)],
  ).join();
  final email = 'fixture-${token(10)}@example.invalid';
  final password = 'Fx-${token(14)}-9a';
  TextField field(String label) => tester.widget<TextField>(
    find.descendant(
      of: find.widgetWithText(AppTextField, label),
      matching: find.byType(TextField),
    ),
  );
  field('Email').controller!.text = email;
  field('Password').controller!.text = password;
  field('Confirm password').controller!.text = password;
  await tester.pump();
  await tester.tap(create);
  await _until(
    tester,
    () => shell.evaluate().isNotEmpty,
    'the signed-in shell',
    timeout: const Duration(seconds: 40),
  );
  return 'throwaway account created through the Create account form';
}

Loaded<Outline> _outline(WidgetTester tester) =>
    switch (_container(tester).read(outlineControllerProvider)) {
      ViewSuccess(:final data) => data,
      final other => throw TestFailure('outline not loaded: $other'),
    };

Future<void> _hub(WidgetTester tester) async {
  _router(tester).go(AppRoutes.constitution);
  try {
    await _until(
      tester,
      () => find.textContaining('Preamble').evaluate().isNotEmpty,
      'the hub',
      timeout: const Duration(seconds: 40),
    );
  } on TestFailure {
    await _shot(tester, 'hub-timeout');
    rethrow;
  }
  await _pumpFor(tester, const Duration(milliseconds: 600));
}

/// Opens [item] by its route and checks what the screen shows against what was loaded.
Future<String> _inspect(WidgetTester tester, OutlineItem item) async {
  final crumb = item.crumb;
  final id = crumb.id!;
  final isArticle = crumb.kind == ItemKind.article;
  _router(tester).go(
    isArticle
        ? AppRoutes.constitutionArticle(id)
        : AppRoutes.constitutionUnit(id),
  );
  final block = find.byType(OfficialTextBlock);
  final headingOnly = !item.hasText;
  if (headingOnly) {
    await _pumpFor(tester, const Duration(milliseconds: 900));
    return 'heading entry (no text) opened';
  }
  // wait for this entry's own state (the previous screen's text block can still
  // be on screen during the route change), then for its text block
  bool settled() {
    final state = isArticle
        ? _container(tester).read(readingControllerProvider(id))
        : _container(tester).read(unitControllerProvider(id));
    return state is ViewSuccess || state is ViewError;
  }

  await _until(tester, settled, '${crumb.key} loaded');
  await _until(tester, () => block.evaluate().isNotEmpty, '${crumb.key} text');
  await _pumpFor(tester, const Duration(milliseconds: 200));
  final shown = tester.widget<OfficialTextBlock>(block.first).text;
  final String? loaded;
  final Structure? structure;
  if (isArticle) {
    final state = _container(tester).read(readingControllerProvider(id));
    final data = state is ViewSuccess<Loaded<ArticleReading>>
        ? state.data.value
        : throw TestFailure('${crumb.key}: $state');
    loaded = data.officialText;
    structure = data.structure;
  } else {
    final state = _container(tester).read(unitControllerProvider(id));
    final data = state is ViewSuccess<Loaded<UnitDetail>>
        ? state.data.value
        : throw TestFailure('${crumb.key}: $state');
    loaded = data.officialText;
    structure = data.structure;
  }
  if (shown != loaded) throw TestFailure('${crumb.key}: text block differs');
  final parts = ['text ${shown.length}'];
  if (structure != null) parts.add('structured');
  if (item.hasExplanation) {
    final provider = isArticle
        ? explanationProvider(id)
        : unitExplanationProvider(id);
    // listened to while waiting: an autoDispose provider read without a listener
    // is rebuilt (and refetched) on every read
    final listening = _container(tester).listen(provider, (_, _) {});
    try {
      await _until(
        tester,
        () => listening.read().hasValue || listening.read().hasError,
        '${crumb.key} explanation',
      );
      final explanation = listening.read();
      if (explanation.hasError || explanation.value == null) {
        throw TestFailure('${crumb.key}: outline says explained, none served');
      }
    } finally {
      listening.close();
    }
    parts.add('explanation');
  } else if (isArticle && item.omitted) {
    final reader = find.byType(ReaderScreen);
    await tester.dragUntilVisible(
      find.textContaining('no explanation is written'),
      reader,
      const Offset(0, -500),
      maxIteration: 30,
    );
    parts.add('omitted: no-explanation line');
  }
  return parts.join(', ');
}

Future<void> _sections(WidgetTester tester, String tag) async {
  for (final section in ConstitutionSection.values) {
    _context = 'section ${section.name} $tag';
    _router(tester).go(AppRoutes.constitutionSection(section.path));
    await _pumpFor(tester, const Duration(milliseconds: 1500));
    await _shot(tester, 'section-${section.name}-$tag-top');
    if (section == ConstitutionSection.parts ||
        section == ConstitutionSection.schedules) {
      await _scrollBy(tester, 1600);
      await _shot(tester, 'section-${section.name}-$tag-mid');
      await _scrollBy(tester, 6000);
      await _shot(tester, 'section-${section.name}-$tag-end');
    }
  }
}

Future<void> _layout(WidgetTester tester, OutlineItem item, String tag) async {
  final crumb = item.crumb;
  _context = 'layout ${crumb.key} $tag';
  _router(tester).go(
    crumb.kind == ItemKind.article
        ? AppRoutes.constitutionArticle(crumb.id!)
        : AppRoutes.constitutionUnit(crumb.id!),
  );
  await _until(
    tester,
    () => find.byType(OfficialTextBlock).evaluate().isNotEmpty,
    '${crumb.key} layout',
  );
  final name = crumb.key.replaceAll(RegExp('[:/]'), '_');
  await _scrollBy(tester, 350);
  await _shot(tester, 'layout-$name-$tag-1');
  await _scrollBy(tester, 1200);
  await _shot(tester, 'layout-$name-$tag-2');
  final extracted = find.text('As extracted');
  if (tag == 'x1' && extracted.evaluate().isNotEmpty) {
    await tester.ensureVisible(extracted.first);
    await tester.tap(extracted.first);
    await _pumpFor(tester, const Duration(milliseconds: 700));
    await _shot(tester, 'layout-$name-$tag-extracted');
  }
}

Future<String> _scrollRestore(WidgetTester tester) async {
  _context = 'scroll restoration';
  _router(tester).go(AppRoutes.constitutionSection('schedules'));
  await _pumpFor(tester, const Duration(milliseconds: 1500));
  await _scrollBy(tester, 600);
  final before = tester
      .state<ScrollableState>(find.byType(Scrollable).first)
      .position;
  final position = before.pixels;
  final maxBefore = before.maxScrollExtent;
  final card = find.byType(SectionCard).hitTestable().first;
  await tester.tap(card);
  await _pumpFor(tester, const Duration(milliseconds: 1500));
  await tester.pageBack();
  await _pumpFor(tester, const Duration(milliseconds: 1200));
  final back = tester
      .state<ScrollableState>(find.byType(Scrollable).first)
      .position;
  final after = back.pixels;
  await _shot(tester, 'back-restores-schedules');
  if ((after - position).abs() > 4) {
    throw TestFailure(
      'list was at $position (max $maxBefore), after back at $after '
      '(max ${back.maxScrollExtent})',
    );
  }
  return 'back to the Schedules list at the same offset ($after of max '
      '${back.maxScrollExtent})';
}

Future<void> _run(WidgetTester tester) async {
  _results['sign-in'] = await _register(tester);
  await _hub(tester);
  final outline = _outline(tester).value;
  final served = outline.items.where((i) => i.crumb.id != null).toList();
  _results['outline'] =
      'items ${outline.items.length}, served ${served.length}, '
      'Articles ${served.where((i) => i.crumb.kind == ItemKind.article).length}';
  _context = 'hub x1';
  await _shot(tester, 'hub-x1-top');
  await _scrollBy(tester, 900);
  await _shot(tester, 'hub-x1-end');
  await _sections(tester, 'x1');

  // every served entry, once
  final outcome = <String, String>{};
  final failed = <String, String>{};
  for (final item in _shotsOnly ? const <OutlineItem>[] : served) {
    _context = item.crumb.key;
    try {
      outcome[item.crumb.key] = await _inspect(tester, item);
    } on Object catch (error) {
      failed[item.crumb.key] = error.toString().split('\n').first;
    }
  }
  final counts = <String, int>{};
  for (final v in outcome.values) {
    for (final p in v.split(', ')) {
      final k = p.startsWith('text ') ? 'with text' : p;
      counts[k] = (counts[k] ?? 0) + 1;
    }
  }
  _results['corpus'] =
      'opened ${outcome.length} of ${served.length}; $counts; '
      'failed ${failed.length}${failed.isEmpty ? '' : ' $failed'}';

  final structured = served
      .where((i) => _structuredKeys.contains(i.crumb.key))
      .toList();
  for (final item in structured) {
    await _layout(tester, item, 'x1');
  }
  try {
    _results['back navigation'] = await _scrollRestore(tester);
  } on Object catch (error) {
    _results['back navigation'] =
        'failed: ${error.toString().split('\n').first}';
  }

  // large text
  _binding.platformDispatcher.textScaleFactorTestValue = 2.0;
  await _hub(tester);
  _context = 'hub x2';
  await _shot(tester, 'hub-x2-top');
  await _sections(tester, 'x2');
  for (final key in [
    'article:21',
    'article:21A',
    'schedule_part:first/I',
    'schedule:fourth',
  ]) {
    final item = served.firstWhere((i) => i.crumb.key == key);
    if (_structuredKeys.contains(key)) {
      await _layout(tester, item, 'x2');
    } else {
      _context = '$key x2';
      await _inspect(tester, item);
      await _shot(tester, 'reader-${key.replaceAll(':', '_')}-x2');
    }
  }
  _binding.platformDispatcher.clearTextScaleFactorTestValue();

  // narrow widths are covered by widget tests: resizing a live device's view
  // stops its frames, so it cannot be inspected here
}

const _structuredKeys = {
  'article:60',
  'article:69',
  'article:159',
  'schedule_part:first/I',
  'schedule_part:first/II',
  'schedule_part:second/PART_A',
  'schedule_part:second/PART_D',
  'schedule:third',
  'schedule:fourth',
  'schedule:eighth',
  'appendix:I',
};

void main() {
  _binding = IntegrationTestWidgetsFlutterBinding.ensureInitialized();
  testWidgets(
    'Learn full-corpus inspection (isolated fixture)',
    (tester) async {
      final previous = FlutterError.onError;
      FlutterError.onError = (details) {
        final text = details.exceptionAsString().split('\n').first;
        (_errors[_context] ??= []).add(text);
      };
      app.main();
      try {
        await _run(tester);
      } on Object catch (error) {
        _results['run'] = 'stopped: ${error.toString().split('\n').first}';
      } finally {
        FlutterError.onError = previous;
      }
      for (final entry in _results.entries) {
        _log('CX_RESULT ${entry.key}: ${entry.value}');
      }
      _log('CX_ERRORS ${_errors.length} contexts');
      for (final entry in _errors.entries) {
        _log('CX_ERROR ${entry.key}: ${entry.value.toSet().join(' | ')}');
      }
      _log('CX_REPORT done');
    },
    timeout: const Timeout(Duration(minutes: 90)),
  );
}
