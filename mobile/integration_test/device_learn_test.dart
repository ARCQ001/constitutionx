// Learn packet P01 (the Preamble, Part I and Articles 1, 2, 2A, 3 and 4), the Part V Articles
// published on 31 Oct (52, 53, 74-78) and the 11 structured layouts, on a device or emulator
// against the real local demo backend. Built as a profile APK with
// `-t integration_test/device_learn_test.dart`, installed with `adb install -r` (data kept)
// and launched with `am start`; never run with `flutter drive`, which uninstalls the app.
//
// The first run signs in through the real Sign in form only when no session is stored: the
// designated synthetic account's credentials are read once from a file the tester placed in
// the app's private storage, deleted at once and never logged. A second launch after the
// first run completed is the restart run: the session, the bookmark and the saved copy must
// have persisted. Text is set through the widgets' controllers and change handlers (Flutter
// level); the native keyboard is not exercised.
//
// Results go to logcat: `CX_STEP` per flow, `CX_TEXT` (base64 chunks of each official text
// exactly as the reader received it, hashed on the laptop against the approved
// fingerprints), `CX_ACTION` when the laptop must take the backend away or give it back,
// `CX_FRAMES` per timed segment and `CX_REPORT` at the end.

import 'dart:async';
import 'dart:convert';
import 'dart:io';
import 'dart:math' as math;

import 'package:constitutionx/core/routing/app_router.dart';
import 'package:constitutionx/features/constitution/application/constitution_controllers.dart';
import 'package:constitutionx/features/constitution/data/constitution_repository.dart';
import 'package:constitutionx/features/constitution/domain/constitution.dart';
import 'package:constitutionx/features/constitution/presentation/constitution_sections.dart';
import 'package:constitutionx/features/constitution/presentation/constitution_text_view.dart';
import 'package:constitutionx/features/constitution/presentation/constitution_widgets.dart';
import 'package:constitutionx/features/constitution/presentation/reader_screen.dart';
import 'package:constitutionx/features/constitution/presentation/structure_view.dart';
import 'package:constitutionx/features/constitution/presentation/unit_screen.dart';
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

/// The platform's own HTTP client (HttpOverrides' default behaviour).
class _RealHttp extends HttpOverrides {}

const _files = '/data/data/com.constitutionx.app/files';
const _signInFile = '$_files/cx_device_signin.json';
const _firstRunDone = '$_files/cx_p01_first_run.json';
const _live = 'http://127.0.0.1:8000/api/v1/health/live';

/// Explanation versions verified in the demo database by P01 (29 Oct); only these are served.
const _approvedExplanation = {
  'preamble': 2,
  'article:1': 2,
  'article:2': 3,
  'article:3': 3,
  'article:4': 2,
  // Part V Articles from the owner's 31 Oct batch (version 1 verified on the demo)
  'article:52': 1,
  'article:53': 1,
  'article:74': 1,
  'article:75': 1,
  'article:76': 1,
  'article:77': 1,
  'article:78': 1,
  // read offline from the saved pack (version 1 verified on the demo)
  'article:21': 1,
  'article:60': 1,
  'schedule:eighth': 1,
};

/// Part V Articles published from the 31 Oct batch, with a phrase each must show.
const _partV = [
  ('article:52', 'There shall be a President of India.'),
  (
    'article:53',
    'The executive power of the Union shall be vested in the President',
  ),
  ('article:74', 'Council of Ministers with the Prime Minister at the head'),
  ('article:75', 'The Prime Minister shall be appointed by the President'),
  ('article:76', 'qualified to be appointed a Judge of the Supreme Court'),
  ('article:77', 'All executive action of the Government of India'),
  (
    'article:78',
    'to communicate to the President all decisions of the Council',
  ),
];

/// The 11 structured reading layouts the owner approved on 31 Oct.
const _layouts = [
  'article:60',
  'article:69',
  'article:159',
  'appendix:I',
  'schedule:third',
  'schedule:fourth',
  'schedule:eighth',
  'schedule_part:first/I',
  'schedule_part:first/II',
  'schedule_part:second/PART_A',
  'schedule_part:second/PART_D',
];

const _bookmarkCandidates = [
  'article:3',
  'article:4',
  'article:1',
  'article:2',
];

final _flows = <String, String>{};
final _crumbs = <String, Crumb>{};

/// Each flow's outcome is recorded and the run goes on, so one failure does not hide the rest.
Future<void> _flow(String name, Future<String> Function() body) async {
  try {
    _flows[name] = 'passed: ${await body()}';
  } on Object catch (error) {
    final text = error.toString().replaceAll('\n', ' | ');
    _flows[name] = 'failed: ${text.substring(0, math.min(400, text.length))}';
  }
  debugPrint('CX_STEP $name: ${_flows[name]}');
}

void _check(bool ok, String what) {
  if (!ok) throw TestFailure(what);
}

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

Future<void> _waitFor(
  WidgetTester tester,
  bool Function() done,
  String what, {
  Duration timeout = const Duration(seconds: 20),
}) async {
  final watch = Stopwatch()..start();
  while (watch.elapsed < timeout) {
    await tester.pump(const Duration(milliseconds: 100));
    if (done()) return;
  }
  throw TestFailure('Timed out waiting for $what');
}

/// Lets a route transition or a short animation finish (spinners never settle).
Future<void> _settle(WidgetTester tester) async {
  for (var i = 0; i < 8; i++) {
    await tester.pump(const Duration(milliseconds: 100));
  }
}

/// Drags the scrollable on screen until [finder] is visible (bounded, no silent pass).
/// Drags until [finder] is hit-testable (bounded, no silent pass). A target that is built
/// but out of view is approached from its own side through the list that holds it; one
/// not built yet is searched for downwards.
Future<void> _scrollTo(
  WidgetTester tester,
  Finder finder, {
  double step = -400,
}) async {
  for (var i = 0; i < 25; i++) {
    await tester.pump(const Duration(milliseconds: 150));
    if (finder.hitTestable().evaluate().isNotEmpty) return;
    var scrollable = find.byType(Scrollable).hitTestable();
    var dy = step;
    if (finder.evaluate().isNotEmpty) {
      final holder = find.ancestor(
        of: finder.first,
        matching: find.byType(Scrollable),
      );
      if (holder.evaluate().isNotEmpty) scrollable = holder.first;
      final target = tester.getRect(finder.first);
      final view = tester.getRect(scrollable.first);
      if (target.bottom <= view.top) {
        dy = -step; // above the viewport: bring it down
      } else if (target.top < view.bottom) {
        dy = target.center.dy < view.center.dy ? 150 : -150; // half covered
      }
    }
    if (scrollable.evaluate().isEmpty) continue;
    await tester.drag(scrollable.first, Offset(0, dy));
    await _settle(tester);
  }
  throw TestFailure('Could not scroll to $finder');
}

/// Moves the screen's vertical list back to its start. Screens restore where the reader
/// left them (the reader saves its position; lists keep their offset), so a check that
/// expects the top of a screen first returns there; lazy lists build only rows near the
/// viewport.
Future<void> _scrollToTop(WidgetTester tester) async {
  for (final element in find.byType(Scrollable).hitTestable().evaluate()) {
    final position = (element as StatefulElement).state is ScrollableState
        ? (element.state as ScrollableState).position
        : null;
    if (position == null || position.axis != Axis.vertical) continue;
    if (position.pixels > position.minScrollExtent) {
      position.jumpTo(position.minScrollExtent);
      await _settle(tester);
    }
    return;
  }
}

/// Drags until [finder] is built (a lazy list builds only rows near the viewport).
Future<void> _scrollUntilBuilt(
  WidgetTester tester,
  Finder finder, {
  double step = -400,
}) async {
  await tester.pump(const Duration(milliseconds: 150));
  if (finder.evaluate().isNotEmpty) return;
  // the list may have been restored part-way down: search it from its start
  await _scrollToTop(tester);
  for (var i = 0; i < 25; i++) {
    await tester.pump(const Duration(milliseconds: 150));
    if (finder.evaluate().isNotEmpty) return;
    final scrollable = find.byType(Scrollable).hitTestable();
    if (scrollable.evaluate().isEmpty) continue;
    await tester.drag(scrollable.first, Offset(0, step));
    await _settle(tester);
  }
  throw TestFailure('Never built: $finder');
}

Finder _tab(String label) =>
    find.descendant(of: find.byType(NavigationBar), matching: find.text(label));

final _hero = find.text('The Preamble');

Finder _card(String key) => find.byWidgetPredicate(
  (w) => w is SectionCard && w.entry.item.crumb.key == key,
);

/// From the hub: the Preamble's card, or a Part's card in the Constitution section.
Future<void> _openTop(WidgetTester tester, String key) async {
  if (key == 'preamble') {
    await _until(tester, _hero);
    await tester.tap(_hero);
  } else {
    await _scrollTo(tester, find.text('Constitution'));
    await tester.tap(find.text('Constitution'));
    await _settle(tester);
    await _scrollUntilBuilt(tester, _card(key));
    await _scrollTo(tester, _card(key));
    await tester.tap(_card(key));
  }
  await _settle(tester);
}

Finder _tile(String key) =>
    find.byWidgetPredicate((w) => w is CrumbTile && w.crumb.key == key);

ProviderContainer _container(WidgetTester tester) =>
    ProviderScope.containerOf(tester.element(find.byType(Navigator).first));

void _go(WidgetTester tester, String location) =>
    GoRouter.of(tester.element(find.byType(Navigator).first)).go(location);

void _push(WidgetTester tester, String location) => unawaited(
  GoRouter.of(
    tester.element(find.byType(Navigator).first),
  ).push<void>(location),
);

String _id(String key) {
  final id = _crumbs[key]?.id;
  if (id == null) throw TestFailure('$key is not served in the outline');
  return id;
}

Finder _readerOf(String key) {
  final id = _id(key);
  return find.byWidgetPredicate((w) => w is ReaderScreen && w.articleId == id);
}

Finder _unitOf(String key) {
  final id = _id(key);
  return find.byWidgetPredicate((w) => w is UnitScreen && w.unitId == id);
}

Finder _screenOf(String key) =>
    key.startsWith('article:') ? _readerOf(key) : _unitOf(key);

/// Base64 chunks short enough for one logcat line each.
void _emitText(String key, String text) {
  final encoded = base64.encode(utf8.encode(text));
  const size = 800;
  final count = math.max(1, (encoded.length / size).ceil());
  for (var i = 0; i < count; i++) {
    final end = math.min((i + 1) * size, encoded.length);
    debugPrint(
      'CX_TEXT $key ${i + 1}/$count ${encoded.substring(i * size, end)}',
    );
  }
}

Future<String> _signInIfNeeded(WidgetTester tester) async {
  final signIn = find.widgetWithText(AppButton, 'Sign in');
  final shell = find.byType(NavigationBar);
  await _until(
    tester,
    find.byWidgetPredicate(
      (_) => signIn.evaluate().isNotEmpty || shell.evaluate().isNotEmpty,
    ),
    timeout: const Duration(seconds: 30),
  );
  if (shell.evaluate().isNotEmpty) {
    return 'a session was already stored: no Sign in form';
  }
  final file = File(_signInFile);
  if (!file.existsSync()) {
    throw TestFailure('Sign in is needed and no credentials file was placed');
  }
  final Map<String, dynamic> credentials;
  try {
    credentials = jsonDecode(file.readAsStringSync()) as Map<String, dynamic>;
  } finally {
    file.deleteSync();
  }
  TextField field(String label) => tester.widget<TextField>(
    find.descendant(
      of: find.widgetWithText(AppTextField, label),
      matching: find.byType(TextField),
    ),
  );
  field('Email').controller!.text = credentials['email'] as String;
  field('Password').controller!.text = credentials['password'] as String;
  await tester.pump();
  await tester.tap(signIn);
  await _until(tester, shell, timeout: const Duration(seconds: 30));
  return 'signed in through the Sign in form (credentials file read once and deleted)';
}

Loaded<Outline> _outline(WidgetTester tester) =>
    switch (_container(tester).read(outlineControllerProvider)) {
      ViewSuccess(:final data) => data,
      final other => throw TestFailure('The outline is not loaded: $other'),
    };

Future<String> _openOutline(WidgetTester tester) async {
  await tester.tap(_tab('Learn'));
  await _until(tester, find.text('Read the Constitution'));
  await tester.tap(find.text('Read the Constitution'));
  await _until(tester, _hero, timeout: const Duration(seconds: 30));
  final loaded = _outline(tester);
  final items = loaded.value.items;
  for (final item in items) {
    _crumbs[item.crumb.key] = item.crumb;
  }
  final served = items.where((i) => i.crumb.id != null).length;
  final articles = items.where((i) => i.crumb.kind == ItemKind.article).length;
  const p01 = [
    'preamble',
    'part:I',
    'article:1',
    'article:2',
    'article:2A',
    'article:3',
    'article:4',
  ];
  final missing = [
    for (final key in p01)
      if (_crumbs[key]?.id == null) key,
  ];
  _check(missing.isEmpty, 'P01 entries not served: $missing');
  final explained = {
    for (final item in items)
      if (item.hasExplanation) item.crumb.key,
  };
  final p01Explained = p01.where(explained.contains).toList();
  final omitted = [
    for (final item in items)
      if (item.omitted && p01.contains(item.crumb.key)) item.crumb.key,
  ];
  // The hub is one lazy list (edition banner, the Preamble card with the opening of its
  // text, the four section tiles, then "On this device"): later tiles are built only
  // when scrolled to, so each is brought into view before it is counted.
  final tiles = <String>[];
  for (final section in ConstitutionSection.values) {
    await _scrollUntilBuilt(tester, find.text(section.title));
    tiles.add(section.title);
  }
  _check(tiles.length == 4, 'hub tiles: $tiles');
  _check(!loaded.fromDevice, 'the outline came from the device copy');
  await _scrollTo(tester, find.text('Constitution'));
  await tester.tap(find.text('Constitution'));
  await _settle(tester);
  await _until(tester, _card('part:III'));
  final cards = [
    for (final key in ['part:I', 'part:III'])
      '${tester.widget<SectionCard>(_card(key)).entry.label}: '
          '${tester.widget<SectionCard>(_card(key)).entry.contents}',
  ];
  await _leave(tester);
  return 'items ${items.length}, served $served, Article entries $articles; '
      'P01 all served; P01 with explanations $p01Explained; '
      'P01 omitted $omitted; hub: Preamble card and tiles $tiles; '
      'Constitution section cards $cards';
}

/// Shows [key]'s screen when another one is on top (a recovery after a failed step).
Future<String> _show(WidgetTester tester, String key) async {
  if (_screenOf(key).evaluate().isNotEmpty) return '';
  _push(
    tester,
    key.startsWith('article:')
        ? AppRoutes.constitutionArticle(_id(key))
        : AppRoutes.constitutionUnit(_id(key)),
  );
  await _settle(tester);
  return ' (opened by route)';
}

/// Waits for [key]'s official text block. A reader that ends in an error, or is still
/// loading after 30 s, fails with its controller's state, so the cause is reported (the
/// error message names it: offline, timeout, internal…) rather than a bare timeout.
Future<void> _awaitText(WidgetTester tester, String key, Finder block) async {
  final id = _id(key);
  ViewState<Object?> state() => key.startsWith('article:')
      ? _container(tester).read(readingControllerProvider(id))
      : _container(tester).read(unitControllerProvider(id));
  final watch = Stopwatch()..start();
  while (watch.elapsed < const Duration(seconds: 30)) {
    await tester.pump(const Duration(milliseconds: 100));
    if (block.evaluate().isNotEmpty) return;
    switch (state()) {
      case ViewError(:final message):
        throw TestFailure('$key reader shows an error: "$message"');
      case ViewSuccess():
        // loaded, but reopened where the reader left it: the text block sits above the
        // part of the lazy list that is built
        await _scrollToTop(tester);
      default:
    }
  }
  throw TestFailure('$key reader shows no text after 30 s; state ${state()}');
}

String _explanationLabel(String key, Loaded<Explanation>? explanation) {
  _check(explanation != null, 'no explanation loaded for $key');
  final version = explanation!.value.version;
  _check(
    version == _approvedExplanation[key],
    '$key explanation version $version, approved ${_approvedExplanation[key]}',
  );
  return 'explanation v$version (approved)'
      '${explanation.fromDevice ? ' from the device copy' : ''}';
}

Future<String> _checkUnit(
  WidgetTester tester,
  String key, {
  required String phrase,
  required bool explained,
  String phase = 'online',
}) async {
  final note = await _show(tester, key);
  final screen = _unitOf(key);
  final block = find.descendant(
    of: screen,
    matching: find.byType(OfficialTextBlock),
  );
  await _awaitText(tester, key, block);
  final id = _id(key);
  final loaded = switch (_container(tester).read(unitControllerProvider(id))) {
    ViewSuccess(:final data) => data,
    final other => throw TestFailure('$key not loaded: $other'),
  };
  final shown = tester.widget<OfficialTextBlock>(block).text;
  _check(shown == loaded.value.officialText, 'the text block differs');
  _emitText('$key@$phase', shown);
  _check(
    find
        .descendant(
          of: screen,
          matching: find.textContaining(phrase, findRichText: true),
        )
        .evaluate()
        .isNotEmpty,
    'not on screen: $phrase',
  );
  // the banner heads the screen: back to the top, which a restored position may hide
  await _scrollToTop(tester);
  final banner = find
      .descendant(of: screen, matching: find.textContaining('You are offline'))
      .evaluate()
      .isNotEmpty;
  _check(banner == loaded.fromDevice, 'offline banner $banner');
  final parts = [
    'text ${shown.length} chars${loaded.fromDevice ? ' from the device copy, offline banner shown' : ' from the server'}$note',
  ];
  if (explained) {
    await _scrollTo(
      tester,
      find.descendant(of: screen, matching: find.byType(ExplanationCard)),
    );
    final explanation = _container(
      tester,
    ).read(unitExplanationProvider(id)).value;
    parts.add(_explanationLabel(key, explanation));
  } else {
    _check(
      find
          .descendant(of: screen, matching: find.textContaining('EXPLANATION'))
          .evaluate()
          .isEmpty,
      'an explanation section is shown',
    );
    parts.add('no explanation section (none approved)');
  }
  return parts.join('; ');
}

Future<String> _checkArticle(
  WidgetTester tester,
  String key, {
  required String phrase,
  required bool explained,
  bool omitted = false,
  String phase = 'online',
}) async {
  final note = await _show(tester, key);
  final screen = _readerOf(key);
  final block = find.descendant(
    of: screen,
    matching: find.byType(OfficialTextBlock),
  );
  await _awaitText(tester, key, block);
  final id = _id(key);
  final loaded = switch (_container(
    tester,
  ).read(readingControllerProvider(id))) {
    ViewSuccess(:final data) => data,
    final other => throw TestFailure('$key not loaded: $other'),
  };
  final article = loaded.value;
  _check(
    'article:${article.number}' == key,
    'opened Article ${article.number}',
  );
  final shown = tester.widget<OfficialTextBlock>(block).text;
  _check(shown == article.officialText, 'the text block differs');
  _emitText('$key@$phase', shown);
  _check(
    find
        .descendant(
          of: screen,
          matching: find.textContaining(phrase, findRichText: true),
        )
        .evaluate()
        .isNotEmpty,
    'not on screen: $phrase',
  );
  _check(article.omitted == omitted, 'omitted is ${article.omitted}');
  // the banner heads the screen: back to the top, which a restored position may hide
  await _scrollToTop(tester);
  final banner = find
      .descendant(of: screen, matching: find.textContaining('You are offline'))
      .evaluate()
      .isNotEmpty;
  _check(banner == loaded.fromDevice, 'offline banner $banner');
  final parts = [
    'text ${shown.length} chars${loaded.fromDevice ? ' from the device copy, offline banner shown' : ' from the server'}$note',
  ];
  if (omitted) {
    _check(
      find
          .descendant(
            of: screen,
            matching: find.text(
              'This Article is printed as omitted in this edition.',
            ),
          )
          .evaluate()
          .isNotEmpty,
      'no omission line',
    );
    parts.add('"This Article is printed as omitted in this edition." shown');
  }
  if (explained) {
    await _scrollTo(
      tester,
      find.descendant(of: screen, matching: find.byType(ExplanationCard)),
    );
    final explanation = _container(tester).read(explanationProvider(id)).value;
    parts.add(_explanationLabel(key, explanation));
  } else {
    final none = find.descendant(
      of: screen,
      matching: find.textContaining(
        omitted ? 'no explanation is written' : 'has not been reviewed yet',
      ),
    );
    await _scrollTo(tester, none);
    parts.add('explanation section: "${tester.widget<Text>(none.first).data}"');
  }
  return parts.join('; ');
}

/// Taps "Previous" or "Next" on [from]'s screen; it must lead to [to].
Future<String> _neighbour(
  WidgetTester tester,
  String from, {
  required String to,
  required bool next,
}) async {
  await _show(tester, from);
  final bar = find.descendant(
    of: _screenOf(from),
    matching: find.byType(NeighbourBar),
  );
  // The bar's centre is the gap between its two buttons, so the bar itself is
  // never hit-testable; wait for it to be built, then scroll to the button.
  await _scrollUntilBuilt(tester, bar);
  final neighbours = tester.widget<NeighbourBar>(bar);
  final crumb = next ? neighbours.next : neighbours.previous;
  _check(crumb?.key == to, '${next ? 'next' : 'previous'} is ${crumb?.key}');
  final label = find.descendant(of: bar, matching: find.text(crumb!.reference));
  await _scrollTo(tester, label);
  await tester.tap(label);
  await _settle(tester);
  await _until(tester, _screenOf(to), timeout: const Duration(seconds: 30));
  return '"${crumb.reference}" opened $to '
      '(previous ${neighbours.previous?.key}, next ${neighbours.next?.key})';
}

ViewState<List<SearchHit>> _searchState(WidgetTester tester) =>
    _container(tester).read(searchControllerProvider);

/// Sets the query as typing would (the field's controller and change handler).
Future<ViewState<List<SearchHit>>> _search(
  WidgetTester tester,
  String query,
) async {
  final field = tester.widget<TextField>(find.byType(TextField).last);
  final before = _searchState(tester);
  field.controller!.text = query;
  field.onChanged!(query);
  await _waitFor(tester, () {
    final state = _searchState(tester);
    return !identical(state, before) &&
        (state is ViewSuccess || state is ViewEmpty || state is ViewError);
  }, 'search "$query"');
  await _settle(tester);
  return _searchState(tester);
}

Future<String> _searchNumber(
  WidgetTester tester,
  String query,
  String key,
) async {
  final state = await _search(tester, query);
  final hits = switch (state) {
    ViewSuccess(:final data) => data,
    final other => throw TestFailure('search "$query": $other'),
  };
  final first = hits.first;
  _check(first.target.key == key, 'first hit ${first.target.key}');
  _check(first.match == HitMatch.number, 'first hit matched ${first.match}');
  final tile = tester.widget<CrumbTile>(find.byType(CrumbTile).first);
  _check(tile.crumb.key == key, 'first row on screen ${tile.crumb.key}');
  return '"$query" → $key first (Article number), ${hits.length} hits';
}

Future<void> _openSearch(WidgetTester tester) async {
  _push(tester, AppRoutes.constitutionSearch);
  await _until(tester, find.text('Search the Constitution'));
}

Future<void> _leave(WidgetTester tester) async {
  await tester.pageBack();
  await _settle(tester);
}

Future<bool> _backendReachable() async {
  final client = HttpClient()..connectionTimeout = const Duration(seconds: 2);
  try {
    final request = await client.getUrl(Uri.parse(_live));
    final response = await request.close().timeout(const Duration(seconds: 3));
    await response.drain<void>();
    return response.statusCode == 200;
  } on Object {
    return false;
  } finally {
    client.close(force: true);
  }
}

Future<void> _awaitBackend(WidgetTester tester, {required bool up}) async {
  final watch = Stopwatch()..start();
  while (watch.elapsed < const Duration(seconds: 90)) {
    if (await _backendReachable() == up) return;
    await tester.pump(const Duration(milliseconds: 500));
  }
  throw TestFailure(
    'The backend did not become ${up ? 'reachable' : 'unreachable'}',
  );
}

/// Pulls the outline down to reload it (the screen's RefreshIndicator).
Future<Loaded<Outline>> _refreshOutline(WidgetTester tester) async {
  final before = _container(tester).read(outlineControllerProvider);
  // pull-to-refresh starts only from the top of the list
  await _scrollToTop(tester);
  await tester.fling(
    find.byType(Scrollable).hitTestable().first,
    const Offset(0, 500),
    1500,
  );
  await _waitFor(
    tester,
    () {
      final state = _container(tester).read(outlineControllerProvider);
      return !identical(state, before) && state is ViewSuccess;
    },
    'the outline to reload',
    timeout: const Duration(seconds: 30),
  );
  await _settle(tester);
  return _outline(tester);
}

Future<void> _toOutline(WidgetTester tester) async {
  _go(tester, AppRoutes.constitution);
  await _settle(tester);
  // the hub keeps its scroll offset: back to its start, where the Preamble card is
  await _until(
    tester,
    find.byWidgetPredicate((_) {
      if (_hero.evaluate().isNotEmpty) return true;
      return find.text('On this device').evaluate().isNotEmpty ||
          find.byType(SectionTile).evaluate().isNotEmpty;
    }),
    timeout: const Duration(seconds: 30),
  );
  await _scrollToTop(tester);
  await _until(tester, _hero, timeout: const Duration(seconds: 10));
}

/// The hub's offline-copy button ("Save", or "Update" once a copy exists), scrolled into
/// view: the card sits under "On this device", after the section tiles.
Future<Finder> _offlineButton(WidgetTester tester) async {
  await _scrollUntilBuilt(
    tester,
    find.byIcon(Icons.download_for_offline_outlined),
  );
  final save = find.widgetWithText(TextButton, 'Save');
  final update = find.widgetWithText(TextButton, 'Update');
  await _until(
    tester,
    find.byWidgetPredicate(
      (_) => save.evaluate().isNotEmpty || update.evaluate().isNotEmpty,
    ),
    timeout: const Duration(seconds: 30),
  );
  final button = save.evaluate().isNotEmpty ? save : update;
  await _scrollTo(tester, button);
  return button;
}

Future<void> _fling(WidgetTester tester, int times) async {
  for (final dy in [-900.0, 900.0]) {
    for (var i = 0; i < times; i++) {
      await tester.fling(
        find.byType(Scrollable).hitTestable().first,
        Offset(0, dy),
        2500,
      );
      await _settle(tester);
    }
  }
}

Future<void> _bookmarksLoaded(WidgetTester tester) => _waitFor(tester, () {
  final state = _container(tester).read(bookmarksControllerProvider);
  return state is ViewSuccess || state is ViewEmpty;
}, 'bookmarks to load');

Future<void> _firstRun(WidgetTester tester) async {
  await _flow('preamble', () async {
    await _openTop(tester, 'preamble');
    return _checkUnit(
      tester,
      'preamble',
      phrase: 'WE, THE PEOPLE OF INDIA',
      explained: true,
    );
  });
  await _flow(
    'preamble next',
    () => _neighbour(tester, 'preamble', to: 'part:I', next: true),
  );
  await _flow(
    'part:I',
    () => _checkUnit(
      tester,
      'part:I',
      phrase: 'THE UNION AND ITS TERRITORY',
      explained: false,
    ),
  );
  await _flow('part:I contents', () async {
    await _show(tester, 'part:I');
    final screen = _unitOf('part:I');
    const contents = [
      'article:1',
      'article:2',
      'article:2A',
      'article:3',
      'article:4',
    ];
    final tiles = <String>[];
    for (final key in contents) {
      final tile = find.descendant(of: screen, matching: _tile(key));
      await _scrollTo(tester, tile);
      tiles.add(tester.widget<CrumbTile>(tile).crumb.title ?? '');
    }
    final first = find.descendant(of: screen, matching: _tile('article:1'));
    await _scrollTo(tester, first);
    await tester.tap(first);
    await _settle(tester);
    await _until(tester, _readerOf('article:1'));
    return 'Articles 1, 2, 2A, 3, 4 listed; 2A titled "${tiles[2]}"; '
        'Article 1 opened from the list';
  });
  const articles = [
    ('article:1', 'India, that is Bharat, shall be a Union of States.', true),
    ('article:2', 'Parliament may by law admit into the Union', true),
    ('article:2A', 'Thirty-sixth Amendment', false),
    ('article:3', 'form a new State by separation of territory', true),
    (
      'article:4',
      'No such law as aforesaid shall be deemed to be an amendment',
      true,
    ),
  ];
  for (final (index, (key, phrase, explained)) in articles.indexed) {
    await _flow(
      key,
      () => _checkArticle(
        tester,
        key,
        phrase: phrase,
        explained: explained,
        omitted: key == 'article:2A',
      ),
    );
    if (index + 1 < articles.length) {
      await _flow(
        '$key next',
        () => _neighbour(tester, key, to: articles[index + 1].$1, next: true),
      );
    }
  }
  await _flow(
    'article:4 previous',
    () => _neighbour(tester, 'article:4', to: 'article:3', next: false),
  );
  for (final (key, phrase) in _partV) {
    await _flow(
      key,
      () => _checkArticle(tester, key, phrase: phrase, explained: true),
    );
  }
  await _flow('structured layouts', () async {
    for (final key in _layouts) {
      await _show(tester, key);
      final screen = _screenOf(key);
      await _until(
        tester,
        find.descendant(of: screen, matching: find.byType(OfficialTextBlock)),
        timeout: const Duration(seconds: 30),
      );
      await _scrollUntilBuilt(
        tester,
        find.descendant(of: screen, matching: find.byType(StructuredBlocks)),
      );
    }
    return 'all ${_layouts.length} approved layouts rendered as structured blocks';
  });

  await _toOutline(tester);
  await _flow('search by Article number', () async {
    await _openSearch(tester);
    final results = <String>[];
    for (final (query, key) in [
      ('4', 'article:4'),
      ('2A', 'article:2A'),
      ('1', 'article:1'),
    ]) {
      results.add(await _searchNumber(tester, query, key));
    }
    await tester.tap(find.byType(CrumbTile).first);
    await _settle(tester);
    await _until(tester, _readerOf('article:1'));
    await _leave(tester);
    await _leave(tester);
    return '${results.join('; ')}; the first result opened Article 1';
  });

  await _toOutline(tester);
  String? bookmarked;
  await _flow('bookmark', () async {
    // The first P01 Article not bookmarked yet; an existing bookmark is never touched.
    _push(tester, AppRoutes.constitutionBookmarks);
    await _settle(tester);
    await _bookmarksLoaded(tester);
    final bookmarks = _container(
      tester,
    ).read(bookmarksControllerProvider.notifier);
    final already = [
      for (final key in _bookmarkCandidates)
        if (bookmarks.isBookmarked(key)) key,
    ];
    final key = _bookmarkCandidates.firstWhere(
      (k) => !bookmarks.isBookmarked(k),
      orElse: () =>
          throw TestFailure('every candidate is bookmarked: $already'),
    );
    await _leave(tester);
    _push(tester, AppRoutes.constitutionArticle(_id(key)));
    await _settle(tester);
    final screen = _readerOf(key);
    await _until(tester, screen);
    final add = find.descendant(
      of: screen,
      matching: find.byTooltip('Bookmark'),
    );
    await _until(tester, add);
    await tester.tap(add);
    await _until(
      tester,
      find.descendant(of: screen, matching: find.byTooltip('Remove bookmark')),
      timeout: const Duration(seconds: 30),
    );
    bookmarked = key;
    _push(tester, AppRoutes.constitutionBookmarks);
    await _settle(tester);
    await _until(tester, _tile(key), timeout: const Duration(seconds: 30));
    await _leave(tester);
    await _leave(tester);
    return '$key bookmarked (button now "Remove bookmark"); listed in Bookmarks'
        '${already.isEmpty ? '' : '; already bookmarked before this run: $already'}';
  });

  await _toOutline(tester);
  await _flow('timed search typing', () async {
    await _openSearch(tester);
    final field = tester.widget<TextField>(find.byType(TextField).last);
    const typed = 'Untouchability';
    await _binding.watchPerformance(() async {
      for (var i = 1; i <= typed.length; i++) {
        final text = typed.substring(0, i);
        field.controller!.text = text;
        field.onChanged!(text);
        await tester.pump(const Duration(milliseconds: 120));
      }
      await _waitFor(
        tester,
        () => _searchState(tester) is ViewSuccess,
        'results for "$typed"',
      );
      await _settle(tester);
    }, reportKey: 'search_typing_frames');
    final hits = switch (_searchState(tester)) {
      ViewSuccess(:final data) => data,
      _ => const <SearchHit>[],
    };
    await _leave(tester);
    return '"$typed" typed 14 changes 120 ms apart; first hit ${hits.first.target.key}';
  });
  await _flow('timed scrolling', () async {
    await _toOutline(tester);
    await _openTop(tester, 'part:III');
    // Part III lists its eight headings ("General", "Right to Equality"…), with the Articles
    // one level down; the contents start once scrolled to (lazy list)
    await _scrollUntilBuilt(
      tester,
      find.descendant(
        of: _unitOf('part:III'),
        matching: find.byType(CrumbTile),
      ),
    );
    await _binding.watchPerformance(
      () => _fling(tester, 4),
      reportKey: 'contents_scroll_frames',
    );
    _push(tester, AppRoutes.constitutionArticle(_id('article:3')));
    await _settle(tester);
    await _until(
      tester,
      find.descendant(
        of: _readerOf('article:3'),
        matching: find.byType(OfficialTextBlock),
      ),
    );
    await _binding.watchPerformance(
      () => _fling(tester, 3),
      reportKey: 'reader_scroll_frames',
    );
    return 'Part III contents flung 4 down and 4 up; Article 3 flung 3 down and 3 up';
  });

  await _toOutline(tester);
  // What a failed save must leave as it was: the copy on the device before this run saves.
  final copyBefore = await _container(
    tester,
  ).read(constitutionRepositoryProvider).offlineArticleCount();
  debugPrint('CX_ACTION go_offline');
  await _flow('save while offline keeps the copy', () async {
    await _awaitBackend(tester, up: false);
    // connections opened before the tunnel went away must idle out first
    await tester.pump(const Duration(seconds: 20));
    await _toOutline(tester);
    await tester.tap(await _offlineButton(tester));
    await _waitFor(
      tester,
      () => _container(tester).read(offlineCopyProvider) is ViewError,
      'the save to fail',
    );
    final message = switch (_container(tester).read(offlineCopyProvider)) {
      ViewError(:final message) => message,
      _ => '',
    };
    final after = await _container(
      tester,
    ).read(constitutionRepositoryProvider).offlineArticleCount();
    _check(after == copyBefore, 'the copy went from $copyBefore to $after');
    await _settle(tester);
    _check(
      find.text(message).evaluate().isNotEmpty,
      'the failure is not shown',
    );
    await _offlineButton(tester); // offered again: the save can be retried
    return 'the save failed with "$message"; the device copy kept its $after '
        'Articles; the button is offered again';
  });
  debugPrint('CX_ACTION go_online');
  await _flow('save for offline reading', () async {
    await _awaitBackend(tester, up: true);
    await _toOutline(tester);
    final served = _outline(tester).value.items
        .where((i) => i.crumb.kind == ItemKind.article && i.crumb.id != null)
        .length;
    final button = await _offlineButton(tester);
    final before = _container(tester).read(offlineCopyProvider);
    final watch = Stopwatch()..start();
    await tester.tap(button);
    await _waitFor(
      tester,
      () {
        final state = _container(tester).read(offlineCopyProvider);
        return !identical(state, before) &&
            (state is ViewSuccess || state is ViewError);
      },
      'the copy to be saved',
      timeout: const Duration(seconds: 90),
    );
    final seconds = (watch.elapsedMilliseconds / 1000).toStringAsFixed(1);
    final state = _container(tester).read(offlineCopyProvider);
    if (state case ViewError(:final message)) {
      throw TestFailure('the save failed: "$message"');
    }
    final count = (state as ViewSuccess<int>).data;
    // success is shown only once the whole pack is stored: items this run never opened
    // are already in the store when it appears
    final store = _container(tester).read(constitutionStoreProvider);
    final article21 = await store.read('article:${_id('article:21')}');
    final eighth = await store.read('unit:${_id('schedule:eighth')}');
    _check(
      count == served,
      'saved $count Articles; the outline serves $served',
    );
    _check(article21 != null, 'Article 21 is not in the store at success');
    _check(
      eighth != null,
      'the Eighth Schedule is not in the store at success',
    );
    await _settle(tester);
    _check(
      find
          .text('$count Articles saved on this device for offline reading.')
          .evaluate()
          .isNotEmpty,
      'the saved count is not on screen',
    );
    return '"$count Articles saved on this device for offline reading." after '
        '${seconds}s; every served Article ($served) stored; Article 21 and the '
        'Eighth Schedule were in the store when success was shown';
  });

  debugPrint('CX_ACTION go_offline');
  await _flow('offline reading', () async {
    await _awaitBackend(tester, up: false);
    // Connections already open through the forward outlive its removal until they idle out
    // (the server closes idle ones after 5 s, the client after 15 s); send nothing meanwhile.
    await tester.pump(const Duration(seconds: 20));
    final outline = await _refreshOutline(tester);
    _check(outline.fromDevice, 'the outline did not come from the device copy');
    _check(
      find.textContaining('You are offline').evaluate().isNotEmpty,
      'no offline banner on the outline',
    );
    final parts = <String>['backend unreachable; outline from the device copy'];
    await _openTop(tester, 'preamble');
    parts.add(
      'Preamble: ${await _checkUnit(tester, 'preamble', phrase: 'WE, THE PEOPLE OF INDIA', explained: true, phase: 'offline')}',
    );
    await _leave(tester);
    await _openTop(tester, 'part:I');
    parts.add(
      'Part I: ${await _checkUnit(tester, 'part:I', phrase: 'THE UNION AND ITS TERRITORY', explained: false, phase: 'offline')}',
    );
    final screen = _unitOf('part:I');
    final omitted = find.descendant(of: screen, matching: _tile('article:2A'));
    await _scrollTo(tester, omitted);
    await tester.tap(omitted);
    await _settle(tester);
    parts.add(
      'Article 2A: ${await _checkArticle(tester, 'article:2A', phrase: 'Thirty-sixth Amendment', explained: false, omitted: true, phase: 'offline')}',
    );
    await _neighbour(tester, 'article:2A', to: 'article:3', next: true);
    await _neighbour(tester, 'article:3', to: 'article:4', next: true);
    parts.add(
      'Article 4 by Next: ${await _checkArticle(tester, 'article:4', phrase: 'No such law as aforesaid shall be deemed to be an amendment', explained: true, phase: 'offline')}',
    );
    // Article 21 sits under Part III's "Right to Freedom" heading: opened by its route
    _push(tester, AppRoutes.constitutionArticle(_id('article:21')));
    await _settle(tester);
    final reader21 = _readerOf('article:21');
    final block21 = find.descendant(
      of: reader21,
      matching: find.byType(OfficialTextBlock),
    );
    await _awaitText(tester, 'article:21', block21);
    await _scrollToTop(tester); // the banner heads the screen
    _check(
      find
          .descendant(
            of: reader21,
            matching: find.textContaining('You are offline'),
          )
          .evaluate()
          .isNotEmpty,
      'Article 21 shows no offline banner',
    );
    parts.add('Article 21 (never opened this run) read from the saved copy');
    // a Schedule with its structured layout and explanation, a laid-out Article and a
    // Part V Article with its explanation, all from the saved pack
    parts.add(
      'Eighth Schedule: ${await _checkUnit(tester, 'schedule:eighth', phrase: 'Assamese', explained: true, phase: 'offline')}',
    );
    await _scrollUntilBuilt(
      tester,
      find.descendant(
        of: _unitOf('schedule:eighth'),
        matching: find.byType(StructuredBlocks),
      ),
    );
    parts.add(
      'Article 60: ${await _checkArticle(tester, 'article:60', phrase: 'Every President and every person acting as President', explained: true, phase: 'offline')}',
    );
    await _scrollUntilBuilt(
      tester,
      find.descendant(
        of: _readerOf('article:60'),
        matching: find.byType(StructuredBlocks),
      ),
    );
    parts.add(
      'Article 74: ${await _checkArticle(tester, 'article:74', phrase: 'Council of Ministers with the Prime Minister at the head', explained: true, phase: 'offline')}',
    );
    await _toOutline(tester);
    await _openSearch(tester);
    final state = await _search(tester, '4');
    final message = switch (state) {
      ViewError(:final message) => message,
      final other => throw TestFailure('offline search showed $other'),
    };
    parts.add('search offline says "$message"');
    await _leave(tester);
    return parts.join('; ');
  });

  debugPrint('CX_ACTION go_online');
  await _flow('reconnection', () async {
    await _awaitBackend(tester, up: true);
    await _toOutline(tester);
    final outline = await _refreshOutline(tester);
    _check(!outline.fromDevice, 'the outline still came from the device copy');
    _check(
      find.textContaining('You are offline').evaluate().isEmpty,
      'the offline banner is still shown',
    );
    _push(tester, AppRoutes.constitutionArticle(_id('article:1')));
    await _settle(tester);
    final article = await _checkArticle(
      tester,
      'article:1',
      phrase: 'India, that is Bharat, shall be a Union of States.',
      explained: true,
      phase: 'reconnected',
    );
    await _toOutline(tester);
    await _openSearch(tester);
    final search = await _searchNumber(tester, '4', 'article:4');
    await _leave(tester);
    return 'backend reachable; outline from the server, no offline banner; '
        'Article 1: $article; search $search';
  });

  final marker = File(_firstRunDone)..createSync(recursive: true);
  marker.writeAsStringSync(
    jsonEncode({
      'bookmark': bookmarked,
      'at': DateTime.now().toUtc().toIso8601String(),
    }),
  );
}

Future<void> _restartRun(WidgetTester tester) async {
  final marker = File(_firstRunDone);
  final first = jsonDecode(marker.readAsStringSync()) as Map<String, dynamic>;
  final bookmarked = first['bookmark'] as String?;
  await _flow('saved copy after restart', () async {
    await _waitFor(
      tester,
      () => _container(tester).read(offlineCopyProvider) is ViewSuccess,
      'the saved copy count',
    );
    final count = switch (_container(tester).read(offlineCopyProvider)) {
      ViewSuccess(:final data) => data,
      _ => -1,
    };
    _check(count > 0, 'no saved copy after the restart');
    return '"$count Articles saved on this device for offline reading." without saving again';
  });
  debugPrint('CX_ACTION go_offline');
  await _flow('offline reading after restart', () async {
    await _awaitBackend(tester, up: false);
    await tester.pump(const Duration(seconds: 20));
    final parts = <String>[];
    _push(tester, AppRoutes.constitutionArticle(_id('article:4')));
    await _settle(tester);
    parts.add(
      'Article 4: ${await _checkArticle(tester, 'article:4', phrase: 'No such law as aforesaid shall be deemed to be an amendment', explained: true, phase: 'offline-after-restart')}',
    );
    _push(tester, AppRoutes.constitutionArticle(_id('article:21')));
    await _settle(tester);
    parts.add(
      'Article 21: ${await _checkArticle(tester, 'article:21', phrase: 'No person shall be deprived of his life or personal liberty', explained: true, phase: 'offline-after-restart')}',
    );
    _push(tester, AppRoutes.constitutionUnit(_id('schedule:eighth')));
    await _settle(tester);
    parts.add(
      'Eighth Schedule: ${await _checkUnit(tester, 'schedule:eighth', phrase: 'Assamese', explained: true, phase: 'offline-after-restart')}',
    );
    return parts.join('; ');
  });
  debugPrint('CX_ACTION go_online');
  await _awaitBackend(tester, up: true);
  await _flow('bookmark after restart', () async {
    _check(bookmarked != null, 'the first run created no bookmark');
    _push(tester, AppRoutes.constitutionBookmarks);
    await _settle(tester);
    await _until(
      tester,
      _tile(bookmarked!),
      timeout: const Duration(seconds: 30),
    );
    await tester.tap(_tile(bookmarked));
    await _settle(tester);
    await _until(
      tester,
      find.descendant(
        of: _readerOf(bookmarked),
        matching: find.byTooltip('Remove bookmark'),
      ),
      timeout: const Duration(seconds: 30),
    );
    return '$bookmarked still listed in Bookmarks and shown bookmarked in the reader';
  });
  await _flow('bookmark added by this run removed again', () async {
    // the account is left as the run found it: only the bookmark this run made is removed
    _check(bookmarked != null, 'the first run created no bookmark');
    final remove = find.descendant(
      of: _readerOf(bookmarked!),
      matching: find.byTooltip('Remove bookmark'),
    );
    await _until(tester, remove);
    await tester.tap(remove);
    await _until(
      tester,
      find.descendant(
        of: _readerOf(bookmarked),
        matching: find.byTooltip('Bookmark'),
      ),
      timeout: const Duration(seconds: 30),
    );
    await _leave(tester);
    return '$bookmarked removed; bookmarks made before the run were never touched';
  });
  await _toOutline(tester);
  await _flow('continue reading after restart', () async {
    // the card sits under "On this device", below the section tiles of the lazy hub list
    final card = find.text('Continue reading');
    await _scrollUntilBuilt(tester, card);
    await _scrollTo(tester, card);
    final label = tester
        .widgetList<Text>(
          find.descendant(
            of: find.ancestor(of: card, matching: find.byType(Column)).first,
            matching: find.byType(Text),
          ),
        )
        .map((t) => t.data)
        .whereType<String>()
        .firstWhere((t) => t != 'Continue reading', orElse: () => '');
    _check(label.isNotEmpty, 'the card names no place');
    await tester.tap(card);
    await _settle(tester);
    await _until(
      tester,
      find.byWidgetPredicate((w) => w is ReaderScreen || w is UnitScreen),
      timeout: const Duration(seconds: 30),
    );
    return '"Continue reading" card shown after the restart for "$label"; it opened '
        'that place';
  });
  marker.deleteSync();
}

void main() {
  // Must come first: otherwise testWidgets installs the automated test binding, which fakes
  // time and stubs every HTTP request.
  _binding = IntegrationTestWidgetsFlutterBinding.ensureInitialized();
  // The integration binding still installs a global HTTP stub; these flows must reach the
  // real backend.
  HttpOverrides.global = _RealHttp();

  testWidgets('P01 on the real backend', (tester) async {
    final restart = File(_firstRunDone).existsSync();
    final errors = <String>[];
    await app.main();
    final appHandler = FlutterError.onError;
    FlutterError.onError = (details) {
      errors.add(details.exceptionAsString().split('\n').first);
      appHandler?.call(details);
    };

    await _flow(
      restart ? 'session after restart' : 'sign in',
      () => _signInIfNeeded(tester),
    );
    await _flow('outline', () => _openOutline(tester));
    if (restart) {
      await _restartRun(tester);
    } else {
      await _firstRun(tester);
    }

    for (final key in [
      'search_typing_frames',
      'contents_scroll_frames',
      'reader_scroll_frames',
    ]) {
      final frames = _binding.reportData?[key];
      if (frames != null) debugPrint('CX_FRAMES $key ${jsonEncode(frames)}');
    }
    final failed = _flows.values.where((v) => v.startsWith('failed')).length;
    debugPrint(
      'CX_REPORT ${jsonEncode({'run': restart ? 'restart' : 'first', 'flows': _flows.length, 'failed': failed, 'flutter_errors': errors})}',
    );
    FlutterError.onError = appHandler;
  });
}
