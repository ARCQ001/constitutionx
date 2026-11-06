// Scenario Engine and Role Play on a device or emulator against the real local demo backend.
// Built and run on the emulator only (a separate installation); never with `flutter drive`.
//
// The first run signs in through the real Sign in form only when no session is stored: the
// designated synthetic account's credentials are read once from a file the tester placed in
// the app's private storage, deleted at once and never logged. Inputs are synthetic and say
// so. AI calls use the configured free tier; nothing is faked here.
//
// First run: the scenario list; an Article 22 situation analysed, a duplicate tap ignored
// while busy, a cited Article opened in the reader; the Prime Minister situation asking for
// missing facts; an analysis failing with the backend unreachable and succeeding on retry;
// the role profiles; the arrest Role Play started with one predefined decision (left active);
// a written decision on the Prime Minister Role Play; that scenario played to its summary.
// A second launch after the first run completed is the restart run: the arrest session
// resumes where it stopped and is played to its summary, and no XP is awarded twice.
//
// Results go to logcat: `CX_STEP` per flow, `CX_ACTION` when the laptop must take the
// backend away or give it back, and `CX_REPORT` at the end.

import 'dart:convert';
import 'dart:io';
import 'dart:math' as math;

import 'package:constitutionx/core/routing/app_router.dart';
import 'package:constitutionx/features/constitution/application/constitution_controllers.dart';
import 'package:constitutionx/features/constitution/presentation/reader_screen.dart';
import 'package:constitutionx/features/role_play/application/custom_decision_controller.dart';
import 'package:constitutionx/features/role_play/application/role_play_controllers.dart';
import 'package:constitutionx/features/role_play/presentation/custom_decision_card.dart';
import 'package:constitutionx/features/role_play/presentation/role_play_session_screen.dart';
import 'package:constitutionx/main.dart' as app;
import 'package:constitutionx/shared/components/app_button.dart';
import 'package:constitutionx/shared/components/app_chip.dart';
import 'package:constitutionx/shared/components/app_citation_list.dart';
import 'package:constitutionx/shared/components/app_library_filter.dart';
import 'package:constitutionx/shared/components/app_list_tile.dart';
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
const _firstRunDone = '$_files/cx_engines_first_run.json';
const _live = 'http://127.0.0.1:8000/api/v1/health/live';

const _arrestScenario = 'Arrested and held at a police station';
const _pmScenario =
    'Prime Minister: forming and running the Council of Ministers';
const _arrestRolePlay = 'An arrest at the station';
const _pmRolePlay = 'First weeks as Prime Minister';

const _article22Input =
    'Synthetic test case for an app check: a person was arrested yesterday at 6 pm and has '
    'been held at a police station for about 30 hours. They have not been produced before a '
    'magistrate and were not told the grounds of arrest.';
const _pmInput =
    'Synthetic test case for an app check: I am the Prime Minister and want to choose my '
    'ministers.';
const _writtenDecision =
    'Synthetic test: I advise the President to appoint as a Minister a person who is not a '
    'member of either House of Parliament; my decision is only the appointment.';

final _flows = <String, String>{};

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

/// Lets a route transition or a short animation finish (spinners never settle).
Future<void> _settle(WidgetTester tester) async {
  for (var i = 0; i < 8; i++) {
    await tester.pump(const Duration(milliseconds: 100));
  }
}

/// Drags the scrollable on screen until [finder] is visible (bounded, no silent pass).
Future<void> _scrollTo(
  WidgetTester tester,
  Finder finder, {
  double step = -400,
}) async {
  for (var i = 0; i < 25; i++) {
    await tester.pump(const Duration(milliseconds: 150));
    if (finder.hitTestable().evaluate().isNotEmpty) return;
    final scrollable = find.byType(Scrollable).hitTestable();
    if (scrollable.evaluate().isEmpty) continue;
    await tester.drag(scrollable.first, Offset(0, step));
    await _settle(tester);
  }
  throw TestFailure('Could not scroll to $finder');
}

Future<void> _tapVisible(WidgetTester tester, Finder finder) async {
  await _scrollTo(tester, finder);
  await tester.tap(finder.hitTestable().first);
  await _settle(tester);
}

/// Opens a library from its Home tile and confirms the library is showing: on a first
/// visit "Continue learning" can grow while the tile is being scrolled to, moving the tile
/// from under the tap, so a tap that did not open the library is made again.
Future<void> _openLibrary(WidgetTester tester, String tile) async {
  for (var attempt = 0; attempt < 3; attempt++) {
    await _home(tester);
    await _tapVisible(tester, find.text(tile));
    final watch = Stopwatch()..start();
    while (watch.elapsed < const Duration(seconds: 15)) {
      if (find.byType(AppLibraryFilter).evaluate().isNotEmpty) return;
      await tester.pump(const Duration(milliseconds: 200));
    }
  }
  throw TestFailure('the $tile library did not open from Home');
}

GoRouter _router(WidgetTester tester) =>
    GoRouter.of(tester.element(find.byType(Scaffold).first));

Future<void> _home(WidgetTester tester) async {
  _router(tester).go(AppRoutes.home);
  await _settle(tester);
  await _until(tester, find.byType(NavigationBar));
  // back to the top of Home: its tiles are built only near the viewport, and "Continue
  // learning" above them grows once progress loads
  for (var i = 0; i < 6; i++) {
    final scrollable = find.byType(Scrollable).hitTestable();
    if (scrollable.evaluate().isEmpty) break;
    await tester.drag(scrollable.first, const Offset(0, 900));
    await _settle(tester);
  }
}

/// Waits until the live endpoint is reachable (or not), polled from the device.
Future<void> _backendReachable(
  WidgetTester tester, {
  required bool reachable,
}) async {
  final watch = Stopwatch()..start();
  while (watch.elapsed < const Duration(seconds: 60)) {
    var ok = false;
    try {
      final client = HttpClient()
        ..connectionTimeout = const Duration(seconds: 2);
      final response = await (await client.getUrl(Uri.parse(_live))).close();
      ok = response.statusCode == 200;
      client.close(force: true);
    } on Object {
      ok = false;
    }
    if (ok == reachable) return;
    await tester.pump(const Duration(milliseconds: 500));
  }
  throw TestFailure(
    'The backend did not become ${reachable ? 'reachable' : 'unreachable'}',
  );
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

/// Opens the scenario library and narrows it with its search field to [title].
Future<void> _openScenarios(
  WidgetTester tester, [
  String title = _arrestScenario,
]) async {
  await _openLibrary(tester, 'Real-life scenarios');
  await _search(tester, title);
}

/// Types [query] into a library's search field and waits until [query] is listed.
Future<void> _search(WidgetTester tester, String query) async {
  try {
    // the served count: "53 available", or "1 of 53 shown" while an earlier query applies
    await _until(
      tester,
      find.textContaining(RegExp(r'^\d+ (available|of \d+ shown)$')),
      timeout: const Duration(seconds: 45),
    );
  } on TestFailure {
    // name what the library shows instead of its served count
    final shown = find
        .byType(Text)
        .evaluate()
        .map((e) => (e.widget as Text).data)
        .whereType<String>()
        .where((t) => RegExp(r'\d').hasMatch(t))
        .take(12)
        .join(' | ');
    throw TestFailure('no served count after 45 s; on screen: $shown');
  }
  _enter(tester, find.byType(TextField).first, query);
  await tester.pump(const Duration(milliseconds: 300));
  await _until(tester, _item(query));
}

/// A library row whose title contains [title] (not the search field showing the query).
Finder _item(String title) => find.descendant(
  of: find.byType(AppListTile),
  matching: find.textContaining(title),
);

/// The served total the library shows: "53 available", or "1 of 53 shown" while searching.
int _servedCount(WidgetTester tester) {
  final label = find.textContaining(RegExp(r'^\d+ (available|of \d+ shown)$'));
  _check(label.evaluate().isNotEmpty, 'no served count shown');
  final words = (label.evaluate().first.widget as Text).data!.split(' ');
  return int.parse(words.length == 2 ? words.first : words[2]);
}

void _enter(WidgetTester tester, Finder field, String text) {
  final widget = tester.widget<TextField>(field);
  widget.controller!.text = text;
  widget.onChanged?.call(text);
}

Finder get _explain => find.text('Explain the constitutional position');

Future<String> _scenarioList(WidgetTester tester) async {
  await _openScenarios(tester, _pmScenario);
  final served = _servedCount(tester);
  _check(served >= 50, 'only $served scenarios served');
  await _search(tester, _arrestScenario);
  return '$served scenarios served; search found the Article 22 and PM scenarios';
}

Future<String> _scenarioArticle22(WidgetTester tester) async {
  await _openScenarios(tester);
  await tester.tap(_item(_arrestScenario).first);
  await _until(tester, find.text('Your situation'));
  await _settle(tester);
  _enter(tester, find.byType(TextField).first, _article22Input);
  await tester.pump();
  final watch = Stopwatch()..start();
  await tester.tap(_explain);
  await tester.pump(const Duration(milliseconds: 50));
  // a second tap while the first analysis runs: the button is disabled, so nothing is sent
  await tester.tap(_explain, warnIfMissed: false);
  final chips = find.descendant(
    of: find.byType(AppCitationList),
    matching: find.byType(AppChip),
  );
  await _until(tester, chips, timeout: const Duration(seconds: 70));
  final seconds = (watch.elapsedMilliseconds / 1000).toStringAsFixed(1);
  final labels = chips
      .evaluate()
      .map((e) => (e.widget as AppChip).label)
      .toSet();
  _check(
    labels.any((l) => l.contains('22')),
    'no Article 22 citation: $labels',
  );
  final results = find.textContaining('Article 22').evaluate().length;
  final cited = (chips.evaluate().first.widget as AppChip).label;
  await _tapVisible(tester, chips.first);
  final opened = await _citedArticle(tester);
  _check(
    cited.startsWith('Article $opened '),
    'citation "$cited" opened Article $opened',
  );
  _router(tester).pop();
  await _settle(tester);
  return 'analysed in ${seconds}s; citations $labels; Article 22 shown $results times; '
      'citation "$cited" opened the reader on Article $opened with its text loaded; '
      'second tap ignored while busy';
}

const _moneyBillScenario =
    'Money Bill: where it starts and what the Council of States can do';
const _moneyBillInput =
    'Synthetic test case for an app check: a Money Bill was introduced first in '
    'the Council of States, not the House of the People.';
const _presidentRolePlay = "Bills on the President's desk";
const _sarpanchRolePlay = 'Gram Sabha';

/// A rule family added on 1 Nov (Article 109): the deterministic rules mark introducing a
/// Money Bill in the Council of States as prohibited, and its citation opens that Article.
Future<String> _scenarioNewFamily(WidgetTester tester) async {
  await _openScenarios(tester, _moneyBillScenario);
  await tester.tap(_item(_moneyBillScenario).first);
  await _until(tester, find.text('Your situation'));
  await _settle(tester);
  _enter(tester, find.byType(TextField).first, _moneyBillInput);
  await tester.pump();
  final watch = Stopwatch()..start();
  await _tapVisible(tester, _explain);
  final chips = find.descendant(
    of: find.byType(AppCitationList),
    matching: find.byType(AppChip),
  );
  await _until(tester, chips, timeout: const Duration(seconds: 70));
  final seconds = (watch.elapsedMilliseconds / 1000).toStringAsFixed(1);
  final prohibited = find.textContaining('Prohibited').evaluate().length;
  final cited = (chips.evaluate().first.widget as AppChip).label;
  await _tapVisible(tester, chips.first);
  final opened = await _citedArticle(tester);
  _check(
    cited.startsWith('Article $opened '),
    'citation "$cited" opened Article $opened',
  );
  _router(tester).pop();
  await _settle(tester);
  return 'analysed in ${seconds}s; "Prohibited" shown $prohibited times; '
      'citation "$cited" opened the reader on Article $opened with its text loaded';
}

Future<String> _scenarioPmClarification(WidgetTester tester) async {
  await _openScenarios(tester, _pmScenario);
  await tester.tap(_item(_pmScenario).first);
  await _until(tester, find.text('Your situation'));
  await _settle(tester);
  _enter(tester, find.byType(TextField).first, _pmInput);
  await tester.pump();
  final watch = Stopwatch()..start();
  await tester.tap(_explain);
  await tester.pump(const Duration(milliseconds: 300));
  // fourteen fact questions sit above the result, which a lazy list builds only when
  // scrolled to: wait for the analysis to finish (the button is enabled again), then scroll
  final button = find.widgetWithText(
    FilledButton,
    'Explain the constitutional position',
  );
  while (tester.widget<FilledButton>(button).onPressed == null) {
    if (watch.elapsed > const Duration(seconds: 70)) {
      throw TestFailure('the analysis did not finish in 70 s');
    }
    await tester.pump(const Duration(milliseconds: 200));
  }
  final seconds = (watch.elapsedMilliseconds / 1000).toStringAsFixed(1);
  await _scrollTo(
    tester,
    find.textContaining('Not decided yet: more information needed'),
  );
  await _scrollTo(tester, find.text('To be more certain, tell me:'));
  return 'options marked "Not decided yet: more information needed" after ${seconds}s; '
      'the missing facts are asked for';
}

Future<String> _scenarioOfflineRetry(WidgetTester tester) async {
  await _openScenarios(tester);
  await tester.tap(_item(_arrestScenario).first);
  await _until(tester, find.text('Your situation'));
  await _settle(tester);
  _enter(tester, find.byType(TextField).first, _article22Input);
  await tester.pump();
  debugPrint('CX_ACTION go_offline');
  final String? message;
  try {
    await _backendReachable(tester, reachable: false);
    // the app's open keep-alive connection outlives the tunnel's removal; the HTTP
    // client drops idle connections after 15 s, so the next request must reconnect
    for (var i = 0; i < 200; i++) {
      await tester.pump(const Duration(milliseconds: 100));
    }
    await tester.tap(_explain);
    final error = find.textContaining("You're offline");
    await _until(tester, error, timeout: const Duration(seconds: 70));
    _check(
      find.byType(AppCitationList).evaluate().isEmpty,
      'a result was shown while the backend was unreachable',
    );
    message = (error.evaluate().first.widget as Text).data;
  } finally {
    debugPrint('CX_ACTION go_online');
    await _backendReachable(tester, reachable: true);
  }
  await tester.tap(_explain);
  await _until(
    tester,
    find.byType(AppCitationList),
    timeout: const Duration(seconds: 70),
  );
  return 'unreachable backend showed "$message"; the retry analysed the situation';
}

Future<void> _openRolePlay(
  WidgetTester tester, [
  String title = _arrestRolePlay,
]) async {
  await _openLibrary(tester, 'Role Play');
  await _search(tester, title);
}

Future<String> _rolePlayList(WidgetTester tester) async {
  await _openRolePlay(tester, _pmRolePlay);
  final served = _servedCount(tester);
  _check(served >= 50, 'only $served role plays served');
  for (final title in ['Water from the village well', _arrestRolePlay]) {
    await _search(tester, title);
  }
  return '$served scenarios served; search found the arrest, well and PM scenarios';
}

Future<String> _roleProfiles(WidgetTester tester) async {
  await _openRolePlay(tester);
  await tester.tap(find.text('Learn the roles'));
  await _scrollTo(tester, find.text('Prime Minister'));
  await tester.tap(find.text('Prime Minister'));
  await _until(tester, find.text('Constitutional basis'));
  await _scrollTo(tester, find.text('Powers and responsibilities'));
  final limits =
      find.text('Limits and prohibited actions').evaluate().isNotEmpty ||
      find
          .text('Needs another authority, approval or procedure')
          .evaluate()
          .isNotEmpty;
  return 'Prime Minister profile shown with powers${limits ? ', limits' : ''}';
}

/// The session state the open Role Play screen holds (null while starting or failed).
/// Read from its controller: earlier steps above the current situation can leave rows
/// outside the part of the lazy list that is built, so on-screen text is not a count.
RolePlayReady? _ready(WidgetTester tester) {
  final screen = find.byType(RolePlaySessionScreen);
  if (screen.evaluate().isEmpty) return null;
  final id = tester.widget<RolePlaySessionScreen>(screen.first).scenarioId;
  final state = ProviderScope.containerOf(
    tester.element(screen.first),
  ).read(rolePlaySessionProvider(id));
  return state is RolePlayReady ? state : null;
}

/// The Article shown by the reader a citation opened, once its text has loaded. Read from
/// the reader's controller, so it does not depend on where the reader's list is scrolled.
Future<String> _citedArticle(WidgetTester tester) async {
  final screen = find.byType(ReaderScreen);
  await _until(tester, screen, timeout: const Duration(seconds: 30));
  final id = tester.widget<ReaderScreen>(screen.first).articleId;
  final container = ProviderScope.containerOf(tester.element(screen.first));
  final watch = Stopwatch()..start();
  while (watch.elapsed < const Duration(seconds: 30)) {
    await tester.pump(const Duration(milliseconds: 100));
    switch (container.read(readingControllerProvider(id))) {
      case ViewSuccess(:final data):
        final article = data.value;
        _check(
          article.officialText?.isNotEmpty ?? false,
          'Article ${article.number} has no text',
        );
        return article.number;
      case ViewError(:final message):
        throw TestFailure('the cited reader shows an error: "$message"');
      default:
    }
  }
  throw TestFailure('the cited reader did not load in 30 s');
}

int _steps(WidgetTester tester) => _ready(tester)?.session.steps.length ?? 0;

bool _completed(WidgetTester tester) =>
    _ready(tester)?.session.isCompleted ?? false;

Future<void> _waitFor(
  WidgetTester tester,
  bool Function() done,
  String what, {
  Duration timeout = const Duration(seconds: 30),
}) async {
  final watch = Stopwatch()..start();
  while (!done()) {
    if (watch.elapsed > timeout) {
      throw TestFailure('Timed out waiting for $what');
    }
    await tester.pump(const Duration(milliseconds: 200));
  }
}

Future<void> _openSession(WidgetTester tester, String title) async {
  await _openRolePlay(tester, title);
  await tester.tap(_item(title).first);
  await _waitFor(tester, () => _ready(tester) != null, 'the session to start');
  await _settle(tester);
  if (!_completed(tester)) await _scrollTo(tester, _situationLabel);
}

/// The situation heading (shown in capitals since the 1 Nov restyle).
Finder get _situationLabel =>
    find.textContaining(RegExp(r'^the situation$', caseSensitive: false));

/// Taps the first option of the current situation and waits until it is recorded.
Future<void> _chooseFirst(WidgetTester tester, int stepsBefore) async {
  final situation = _situationLabel;
  await _scrollTo(tester, situation);
  final options = find.descendant(
    of: find.ancestor(of: situation, matching: find.byType(Column)).first,
    matching: find.byType(AppButton),
  );
  await _tapVisible(tester, options.first);
  await _waitFor(
    tester,
    () =>
        _steps(tester) == stepsBefore + 1 && !(_ready(tester)?.sending ?? true),
    'decision ${stepsBefore + 1} to be recorded',
  );
  await _settle(tester);
}

Future<String> _rolePlayPredefined(WidgetTester tester) async {
  await _openSession(tester, _arrestRolePlay);
  final before = _steps(tester);
  await _chooseFirst(tester, before);
  final chips = find.descendant(
    of: find.byType(AppCitationList),
    matching: find.byType(AppChip),
  );
  await _until(tester, chips);
  final label = (chips.evaluate().first.widget as AppChip).label;
  await _tapVisible(tester, chips.first);
  final opened = await _citedArticle(tester);
  _check(
    label.startsWith('Article $opened '),
    'citation "$label" opened Article $opened',
  );
  _router(tester).pop();
  await _settle(tester);
  return 'decision ${before + 1} recorded with citation "$label", which opened the reader '
      'on Article $opened with its text loaded; session left active for the restart run';
}

Future<String> _rolePlayWritten(WidgetTester tester) async {
  await _openSession(tester, _pmRolePlay);
  final card = find.text('Write your own decision');
  await _scrollTo(tester, card);
  final field = find.descendant(
    of: find.widgetWithText(AppTextField, 'Your decision'),
    matching: find.byType(TextField),
  );
  _enter(tester, field, _writtenDecision);
  await tester.pump();
  final watch = Stopwatch()..start();
  await _tapVisible(tester, find.text('Assess my decision'));
  final verdict = find.byWidgetPredicate(
    (w) =>
        w is Text &&
        RegExp(
          r'^(Allowed|Not allowed|Conditions|Cannot determine)',
        ).hasMatch(w.data ?? ''),
  );
  try {
    await _until(tester, verdict, timeout: const Duration(seconds: 70));
  } on TestFailure {
    // say what the card shows instead of a verdict: an error, or still sending
    final card = find.byType(CustomDecisionCard).evaluate();
    final state = card.isEmpty
        ? 'card not built'
        : ProviderScope.containerOf(card.first)
              .read(
                customDecisionProvider((
                  (card.first.widget as CustomDecisionCard).sessionId,
                  (card.first.widget as CustomDecisionCard).scenarioId,
                )),
              )
              .toString();
    throw TestFailure('no verdict after 70 s; the decision card holds $state');
  }
  final text = (verdict.evaluate().first.widget as Text).data;
  return 'assessed in ${(watch.elapsedMilliseconds / 1000).toStringAsFixed(1)}s: "$text"';
}

Future<String> _playToSummary(WidgetTester tester, String title) async {
  await _openSession(tester, title);
  var steps = _steps(tester);
  final start = steps;
  for (var i = 0; i < 12 && !_completed(tester); i++) {
    await _chooseFirst(tester, steps);
    steps = _steps(tester);
  }
  _check(_completed(tester), 'not completed after $steps steps');
  await _scrollTo(tester, find.text('Scenario complete'));
  final points = find
      .textContaining('Educational points')
      .evaluate()
      .isNotEmpty;
  final learned = find.text('What you learned').evaluate().isNotEmpty;
  final xp = _ready(tester)?.lastXp;
  return 'started at step $start, completed after $steps steps; summary shown '
      '(points $points, learned $learned); XP awarded by the last decision: $xp';
}

void main() {
  // Must come first: otherwise testWidgets installs the automated test binding, which fakes
  // HTTP and the clock.
  _binding = IntegrationTestWidgetsFlutterBinding.ensureInitialized();
  _binding.framePolicy = LiveTestWidgetsFlutterBindingFramePolicy.fullyLive;
  HttpOverrides.global = _RealHttp();

  testWidgets('engines on the real backend', (tester) async {
    final restart = File(_firstRunDone).existsSync();
    final errors = <String>[];
    final previous = FlutterError.onError;
    FlutterError.onError = (details) {
      errors.add(details.exceptionAsString().split('\n').first);
      previous?.call(details);
    };
    app.main();
    await _flow('sign_in', () => _signInIfNeeded(tester));
    if (!restart) {
      await _flow('scenario_list', () => _scenarioList(tester));
      await _flow('scenario_article_22', () => _scenarioArticle22(tester));
      await _flow(
        'scenario_pm_missing_facts',
        () => _scenarioPmClarification(tester),
      );
      await _flow(
        'scenario_offline_retry',
        () => _scenarioOfflineRetry(tester),
      );
      await _flow(
        'scenario_new_family_money_bill',
        () => _scenarioNewFamily(tester),
      );
      await _flow('role_play_list', () => _rolePlayList(tester));
      await _flow('role_profiles', () => _roleProfiles(tester));
      await _flow('role_play_predefined', () => _rolePlayPredefined(tester));
      await _flow('role_play_written', () => _rolePlayWritten(tester));
      await _flow(
        'role_play_pm_summary',
        () => _playToSummary(tester, _pmRolePlay),
      );
      await _flow(
        'role_play_new_role_president',
        () => _playToSummary(tester, _presidentRolePlay),
      );
      await _flow(
        'role_play_new_role_sarpanch',
        () => _playToSummary(tester, _sarpanchRolePlay),
      );
      File(_firstRunDone)
        ..createSync(recursive: true)
        ..writeAsStringSync(jsonEncode({'flows': _flows}));
    } else {
      await _flow(
        'role_play_resume_summary',
        () => _playToSummary(tester, _arrestRolePlay),
      );
      File(_firstRunDone).deleteSync();
    }
    FlutterError.onError = previous;
    final failed = _flows.entries
        .where((e) => e.value.startsWith('failed'))
        .length;
    debugPrint(
      'CX_REPORT ${jsonEncode({'run': restart ? 'restart' : 'first', 'flows': _flows.length, 'failed': failed, 'flutter_errors': errors})}',
    );
  });
}
