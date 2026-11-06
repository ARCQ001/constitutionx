// The reading journey, end to end — REQ-FE-001, REQ-FE-009, REQ-PERF-003,
// REQ-CNT-010, REQ-ERR-003; ADR 0012 (mobile contract, D-M1).
//
// The whole app over a scripted API serving the committed Part III records:
// sign in, page through the list, open an Article from the second page, read
// its official text as committed, and come back to the list as it was left.
// Every request is checked, in order. The omitted Articles and a rate-limited
// read are taken end to end as well.

import 'dart:async';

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
import 'package:constitutionx/shared/components/app_skeleton.dart';
import 'package:constitutionx/shared/models/view_state.dart';
import 'package:dio/dio.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';

import '../support/progress_fakes.dart';
import '../support/fake_api_adapter.dart';
import '../support/part_iii_api.dart';
import '../support/part_iii_texts.dart';

Finder _inDetail(Finder matching) =>
    find.descendant(of: find.byType(ArticleDetailScreen), matching: matching);

ArticlesState _articles(WidgetTester tester) => ProviderScope.containerOf(
  tester.element(find.byType(ConstitutionXApp)),
).read(articlesControllerProvider);

/// The official text's rendered blocks, visible characters only.
List<String> _blocks(WidgetTester tester) => [
  for (final text in tester.widgetList<Text>(
    find.descendant(
      of: find.byType(OfficialTextView),
      matching: find.byType(Text),
    ),
  ))
    text.textSpan!.toPlainText(includeSemanticsLabels: false),
];

/// The italic runs on screen, in order.
List<String> _italics(WidgetTester tester) {
  final runs = <String>[];
  for (final text in tester.widgetList<Text>(
    find.descendant(
      of: find.byType(OfficialTextView),
      matching: find.byType(Text),
    ),
  )) {
    text.textSpan!.visitChildren((span) {
      if (span is TextSpan &&
          span.text != null &&
          span.style?.fontStyle == FontStyle.italic) {
        runs.add(span.text!);
      }
      return true;
    });
  }
  return runs;
}

void main() {
  testWidgets('sign in, page through the list, read Article 31C from page '
      '2 as committed, and come back to the list as it was left', (
    tester,
  ) async {
    final handle = tester.ensureSemantics();
    final log = <String>[];
    final detail = Completer<ResponseBody>();
    final app = await startPartIIIApp(
      tester,
      signedIn: false,
      log: log,
      script: (api) => api.on('GET', partIIIPath('31C'), (_) => detail.future),
    );
    await signInAsA2(tester, app.api);
    expect(find.byType(ArticlesScreen), findsOneWidget);

    // Page 2 is asked for at 70% depth, and appended.
    final list = listPosition(tester);
    list.jumpTo(list.maxScrollExtent * 0.75);
    await pumpUntil(
      tester,
      () => switch (_articles(tester)) {
        ViewSuccess(:final data) => data.page == 2,
        _ => false,
      },
    );
    await tester.pumpAndSettle();

    // Open Article 31C, a page 2 row with italics and four notes.
    final row = find.byKey(ValueKey<String>(partIIIId('31C')));
    await tester.scrollUntilVisible(
      row,
      200,
      scrollable: find.descendant(
        of: find.byType(ArticlesScreen),
        matching: find.byType(Scrollable),
      ),
    );
    final offset = listPosition(tester).pixels;
    await tester.tap(row);
    await pumpUntil(
      tester,
      () => app.api.count('GET', partIIIPath('31C')) == 1,
    );
    await pumpUntil(
      tester,
      () => _inDetail(find.byType(AppSkeleton)).evaluate().isNotEmpty,
    ); // held: the skeleton, not a blank screen
    expect(find.byType(OfficialTextView), findsNothing);

    detail.complete(json(200, partIIIDetail('31C')));
    await pumpUntil(
      tester,
      () => find.byType(OfficialTextView).evaluate().isNotEmpty,
    );
    await tester.pumpAndSettle();

    // The committed text, through JSON, Dio and the DTOs, untouched.
    final text = partIIITexts['31C']!;
    expect(
      tester.widget<OfficialTextView>(find.byType(OfficialTextView)).text,
      text,
    );
    final parsed = OfficialText.parse(text);
    expect(_italics(tester), [
      for (final runs in [
        ...parsed.paragraphs,
        for (final n in parsed.notes) n.runs,
      ])
        for (final run in runs)
          if (run case OfficialWords(
            :final text,
            italic: true,
          ) when text.isNotEmpty)
            text,
    ]);
    final blocks = _blocks(tester);
    expect(blocks, hasLength(parsed.paragraphs.length + parsed.notes.length));
    for (final note in parsed.notes) {
      final raised = OfficialTextView.superscript(note.number);
      expect(blocks.where((b) => b.startsWith('$raised ')), hasLength(1));
      expect(
        find.bySemanticsLabel(RegExp('^note ${note.number} ')),
        findsOneWidget,
      );
    }
    expect(_inDetail(find.text(partIIITitles['31C']!)), findsOneWidget);
    expect(_inDetail(find.text('Fixture document')), findsOneWidget);
    expect(_inDetail(find.text('Version: 1 May 2026')), findsOneWidget);
    expect(_inDetail(find.text('In force from: 1 May 2026')), findsOneWidget);

    // Back: the list as it was left, all 30 rows, the same offset.
    await tester.pageBack();
    await tester.pumpAndSettle();
    expect(find.byType(ArticleDetailScreen), findsNothing);
    expect(listPosition(tester).pixels, offset);
    final kept = (_articles(tester) as ViewSuccess<ArticleList>).data;
    expect((kept.items.length, kept.page, kept.hasNext), (30, 2, false));

    // Every request, in order: nothing reloaded, nothing asked twice.
    // The Article's own requests; the progress panel's reads are checked apart.
    expect(withoutProgressReads(log), [
      'store.read',
      'POST /auth/login no bearer',
      'store.write',
      'GET $articlesPath Bearer a-2',
      'GET $articlesPath Bearer a-2',
      'GET ${partIIIPath('31C')} Bearer a-2',
    ]);
    expect(readProgress(log), isTrue);
    expect(
      [
        for (final r in app.api.requests)
          if (r.path == articlesPath) r.queryParameters,
      ],
      [
        {'page': 1, 'page_size': 20},
        {'page': 2, 'page_size': 20},
      ],
    );
    handle.dispose();
  });

  testWidgets('an omitted Article, read end to end, is its omission note '
      'alone, with its provenance (Article 32A)', (tester) async {
    final app = await startPartIIIApp(tester);

    appRouter(tester).go(AppRoutes.article(partIIIId('32A')));
    await pumpUntil(
      tester,
      () => find.byType(OfficialTextView).evaluate().isNotEmpty,
    );
    await tester.pumpAndSettle();

    final text = partIIITexts['32A']!;
    final parsed = OfficialText.parse(text);
    expect(omittedPartIII, contains('32A'));
    expect(
      tester.widget<OfficialTextView>(find.byType(OfficialTextView)).text,
      text,
    );
    expect(parsed.paragraphs, hasLength(1));
    final blocks = _blocks(tester);
    expect(blocks, hasLength(1 + parsed.notes.length));
    expect(blocks.first, contains('—Omitted by'));
    expect(_inDetail(find.text('Fixture document')), findsOneWidget);
    expect(app.api.count('GET', partIIIPath('32A')), 1);
  });

  testWidgets('a rate-limited read offers "Try again", which asks the API '
      'again with the bearer and shows the Article (REQ-ERR-003)', (
    tester,
  ) async {
    final answers = [
      json(429, envelope('RATE_LIMITED')),
      json(200, partIIIDetail('21A')),
    ];
    final app = await startPartIIIApp(
      tester,
      script: (api) =>
          api.on('GET', partIIIPath('21A'), (_) => answers.removeAt(0)),
    );

    appRouter(tester).go(AppRoutes.article(partIIIId('21A')));
    await pumpUntil(
      tester,
      () => find.widgetWithText(AppButton, 'Try again').evaluate().isNotEmpty,
    );
    await tester.pumpAndSettle();
    expect(find.widgetWithText(AppButton, 'Back to Articles'), findsNothing);

    await tester.tap(find.widgetWithText(AppButton, 'Try again'));
    await pumpUntil(
      tester,
      () => find.byType(OfficialTextView).evaluate().isNotEmpty,
    );
    await tester.pumpAndSettle();

    expect(app.api.bearers('GET', partIIIPath('21A')), [
      'Bearer access-1',
      'Bearer access-1',
    ]);
    expect(_inDetail(find.text(partIIITitles['21A']!)), findsOneWidget);
  });
}
