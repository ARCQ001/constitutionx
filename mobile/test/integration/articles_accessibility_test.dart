// Articles accessibility, end to end — REQ-A11Y-002, REQ-A11Y-003,
// REQ-A11Y-004, REQ-A11Y-005, REQ-A11Y-008; REQ-UIX-013; ADR 0007.
//
// The whole app over the scripted Part III API, in both themes. The list and
// the detail meet flutter_test's contrast, touch-target and labelling
// guidelines as rendered; the error states keep their actions at 200% text; a
// screen reader can open an Article from its row, read it in a sensible
// order, and use every action through semantics alone.

import 'package:constitutionx/core/routing/app_router.dart';
import 'package:constitutionx/features/articles/application/articles_controller.dart';
import 'package:constitutionx/features/articles/application/articles_list.dart';
import 'package:constitutionx/features/articles/data/articles_remote_data_source.dart';
import 'package:constitutionx/features/articles/domain/official_text.dart';
import 'package:constitutionx/features/articles/presentation/article_detail_screen.dart';
import 'package:constitutionx/features/articles/presentation/articles_screen.dart';
import 'package:constitutionx/features/articles/presentation/official_text_view.dart';
import 'package:constitutionx/main.dart';
import 'package:constitutionx/shared/components/app_button.dart';
import 'package:constitutionx/shared/models/view_state.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';

import '../support/fake_api_adapter.dart';
import '../support/part_iii_api.dart';
import '../support/part_iii_texts.dart';

ArticlesState _articles(WidgetTester tester) => ProviderScope.containerOf(
  tester.element(find.byType(ConstitutionXApp)),
).read(articlesControllerProvider);

/// Runs the test in [brightness], restoring the platform afterwards.
void _theme(WidgetTester tester, Brightness brightness) {
  tester.platformDispatcher.platformBrightnessTestValue = brightness;
  addTearDown(tester.platformDispatcher.clearAllTestValues);
}

Future<void> _meetsTouchAndLabelling(WidgetTester tester) async {
  await expectLater(tester, meetsGuideline(androidTapTargetGuideline));
  await expectLater(tester, meetsGuideline(iOSTapTargetGuideline));
  await expectLater(tester, meetsGuideline(labeledTapTargetGuideline));
}

Future<void> _meetsAll(WidgetTester tester) async {
  await _meetsTouchAndLabelling(tester);
  await expectLater(tester, meetsGuideline(textContrastGuideline));
}

/// Opens Article [number] and waits until its body or an error shows.
Future<void> _open(WidgetTester tester, String number) async {
  appRouter(tester).go(AppRoutes.article(partIIIId(number)));
  await pumpUntil(
    tester,
    () =>
        find.byType(OfficialTextView).evaluate().isNotEmpty ||
        find.byType(AppButton).evaluate().isNotEmpty,
  );
  await tester.pumpAndSettle();
}

/// Scripts Article 21A to fail with [status] and [code].
void Function(FakeApiAdapter) _failing21A(int status, String code) =>
    (api) =>
        api.on('GET', partIIIPath('21A'), (_) => json(status, envelope(code)));

const _errors = {
  'Try again': (503, 'UPSTREAM_UNAVAILABLE'),
  'Back to Articles': (404, 'ARTICLE_NOT_FOUND'),
};

void main() {
  for (final brightness in Brightness.values) {
    testWidgets('${brightness.name}: the Articles list meets the contrast, '
        'touch-target and labelling guidelines', (tester) async {
      _theme(tester, brightness);
      final handle = tester.ensureSemantics();
      await startPartIIIApp(tester);

      expect(find.byType(ArticleListItem), findsWidgets);
      await _meetsAll(tester);
      handle.dispose();
    });

    testWidgets('${brightness.name}: Article 15 meets the contrast, '
        'touch-target and labelling guidelines', (tester) async {
      _theme(tester, brightness);
      final handle = tester.ensureSemantics();
      await startPartIIIApp(tester);
      await _open(tester, '15');

      expect(find.byType(OfficialTextView), findsOneWidget);
      await _meetsAll(tester);
      handle.dispose();
    });
  }

  for (final MapEntry(key: action, value: (status, code)) in _errors.entries) {
    testWidgets('the "$action" error state meets the touch-target and '
        'labelling guidelines, and heads itself', (tester) async {
      final handle = tester.ensureSemantics();
      await startPartIIIApp(tester, script: _failing21A(status, code));
      await _open(tester, '21A');

      expect(find.widgetWithText(AppButton, action), findsOneWidget);
      expect(
        tester.getSemantics(find.text('Something went wrong')),
        isSemantics(isHeader: true),
      );
      await _meetsTouchAndLabelling(tester);
      handle.dispose();
    });

    testWidgets('the "$action" error state keeps its action at 200% text '
        '(REQ-A11Y-005)', (tester) async {
      tester.platformDispatcher.textScaleFactorTestValue = 2.0;
      addTearDown(tester.platformDispatcher.clearAllTestValues);
      await startPartIIIApp(tester, script: _failing21A(status, code));
      await _open(tester, '21A');

      expect(tester.takeException(), isNull);
      final button = find.widgetWithText(AppButton, action);
      await tester.ensureVisible(button);
      expect(button.hitTestable(), findsOneWidget);
    });
  }

  testWidgets('the inline next-page "Try again" meets the touch-target and '
      'labelling guidelines', (tester) async {
    final handle = tester.ensureSemantics();
    await startPartIIIApp(
      tester,
      script: (api) => api.on(
        'GET',
        articlesPath,
        (request) => request.queryParameters['page'] == 1
            ? json(200, partIIIPage(1))
            : json(503, envelope('UPSTREAM_UNAVAILABLE')),
      ),
    );
    final list = listPosition(tester);
    list.jumpTo(list.maxScrollExtent * 0.75);
    // The footer is past what the list has built, so wait on the state: the
    // second page has failed.
    await pumpUntil(
      tester,
      () => switch (_articles(tester)) {
        ViewSuccess(:final data) => data.next is NextPageFailed,
        _ => false,
      },
    );
    await tester.pumpAndSettle();
    list.jumpTo(list.maxScrollExtent);
    await tester.pumpAndSettle();

    expect(
      find.widgetWithText(AppButton, 'Try again').hitTestable(),
      findsOneWidget,
    );
    await _meetsTouchAndLabelling(tester);
    handle.dispose();
  });

  testWidgets("a screen reader opens Article 21A from its row, which reads as "
      'one sentence, and comes back through "Back"', (tester) async {
    final handle = tester.ensureSemantics();
    final app = await startPartIIIApp(tester);
    final rowLabel =
        'Article 21A, ${partIIITitles['21A']}, III, Verified source';
    await tester.scrollUntilVisible(
      find.byKey(ValueKey<String>(partIIIId('21A'))),
      200,
      scrollable: find.descendant(
        of: find.byType(ArticlesScreen),
        matching: find.byType(Scrollable),
      ),
    );
    final offset = listPosition(tester).pixels;

    expect(
      find.semantics.byLabel(rowLabel).evaluate().single,
      isSemantics(isButton: true, hasTapAction: true),
    );
    tester.semantics.tap(find.semantics.byLabel(rowLabel));
    await pumpUntil(
      tester,
      () => find.byType(OfficialTextView).evaluate().isNotEmpty,
    );
    await tester.pumpAndSettle();
    expect(app.api.count('GET', partIIIPath('21A')), 1);
    expect(
      find.descendant(
        of: find.byType(ArticleDetailScreen),
        matching: find.text(partIIITitles['21A']!),
      ),
      findsOneWidget,
    );

    tester.semantics.tap(find.semantics.byLabel('Back'));
    await tester.pumpAndSettle();
    expect(find.byType(ArticleDetailScreen), findsNothing);
    expect(listPosition(tester).pixels, offset);
    handle.dispose();
  });

  testWidgets('Article 15 reads in order: back, reference, title, status, '
      'the official text and its notes, then the source (REQ-A11Y-008)', (
    tester,
  ) async {
    // Tall enough that the whole Article is laid out, so the traversal does
    // not depend on what a scroll view keeps offscreen.
    tester.view
      ..physicalSize = const Size(800, 12000)
      ..devicePixelRatio = 1;
    addTearDown(tester.view.reset);
    final handle = tester.ensureSemantics();
    await startPartIIIApp(tester);
    await _open(tester, '15');

    final parsed = OfficialText.parse(partIIITexts['15']!);
    String plain(List<OfficialRun> runs) => [
      for (final run in runs)
        if (run case OfficialWords(:final text)) text,
    ].join();
    expect(
      tester.semantics.simulatedAccessibilityTraversal(),
      containsAllInOrder(<Matcher>[
        isSemantics(label: 'Back'),
        isSemantics(label: 'Article 15'),
        isSemantics(label: 'Article 15 · III'),
        isSemantics(label: partIIITitles['15'], isHeader: true),
        isSemantics(label: 'Verified source'),
        isSemantics(label: plain(parsed.paragraphs.first)),
        isSemantics(label: 'note 1 ${plain(parsed.notes.first.runs)}'),
        isSemantics(label: 'Source'),
        isSemantics(label: 'Fixture document'),
        isSemantics(label: 'Fixture authority'),
        isSemantics(label: 'Version: 1 May 2026'),
        isSemantics(label: 'In force from: 1 May 2026'),
      ]),
    );
    handle.dispose();
  });

  testWidgets('"Try again" offers its tap to a screen reader, and using it '
      'reads the Article', (tester) async {
    final handle = tester.ensureSemantics();
    final answers = [
      json(503, envelope('UPSTREAM_UNAVAILABLE')),
      json(200, partIIIDetail('21A')),
    ];
    final app = await startPartIIIApp(
      tester,
      script: (api) =>
          api.on('GET', partIIIPath('21A'), (_) => answers.removeAt(0)),
    );
    await _open(tester, '21A');

    expect(
      find.semantics.byLabel('Try again').evaluate().single,
      isSemantics(isButton: true, hasTapAction: true),
    );
    tester.semantics.tap(find.semantics.byLabel('Try again'));
    await pumpUntil(
      tester,
      () => find.byType(OfficialTextView).evaluate().isNotEmpty,
    );
    await tester.pumpAndSettle();
    expect(app.api.count('GET', partIIIPath('21A')), 2);
    handle.dispose();
  });

  testWidgets('"Back to Articles" offers its tap to a screen reader, and '
      'using it returns to the list (ADR 0007)', (tester) async {
    final handle = tester.ensureSemantics();
    await startPartIIIApp(
      tester,
      script: _failing21A(404, 'ARTICLE_NOT_FOUND'),
    );
    await _open(tester, '21A');

    expect(
      find.semantics.byLabel('Back to Articles').evaluate().single,
      isSemantics(isButton: true, hasTapAction: true),
    );
    tester.semantics.tap(find.semantics.byLabel('Back to Articles'));
    await tester.pumpAndSettle();
    expect(find.byType(ArticleDetailScreen), findsNothing);
    expect(find.byType(ArticlesScreen), findsOneWidget);
    handle.dispose();
  });
}
