// Learn's whole-Constitution screens — ADR 0019.
//
// The whole app over a scripted Constitution API: the way in from Learn, the
// official structure, a Part's contents, the reader keeping official text,
// source and explanation visibly apart, an omitted Article shown with the
// source's own note and no invented text, search telling 21 from 21A, and the
// device copy read offline with its edition named.

import 'package:constitutionx/core/routing/app_router.dart';
import 'package:constitutionx/features/constitution/presentation/constitution_screen.dart';
import 'package:constitutionx/features/constitution/presentation/constitution_sections.dart';
import 'package:constitutionx/features/constitution/presentation/reader_screen.dart';
import 'package:constitutionx/features/progress/presentation/progress_panel.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

import '../support/constitution_api.dart';
import '../support/fake_api_adapter.dart';
import '../support/fake_auth_app.dart';
import '../support/learn_api.dart';
import '../support/part_iii_api.dart';

Future<FakeAuthApp> _start(
  WidgetTester tester, {
  String location = AppRoutes.learn,
}) async {
  tester.view
    ..physicalSize = const Size(1080, 4000)
    ..devicePixelRatio = 2;
  addTearDown(tester.view.reset);
  final app = await FakeAuthApp.start();
  scriptPartIII(app.api);
  scriptLearn(app.api);
  scriptConstitution(app.api);
  await tester.pumpWidget(app.widget);
  await tester.pumpAndSettle();
  appRouter(tester).go(location);
  await tester.pumpAndSettle();
  return app;
}

void main() {
  testWidgets(
    'Learn leads to the Constitution hub: the Preamble, then the Parts, '
    'Schedules, Appendices and Amendments as searchable cards',
    (tester) async {
      await _start(tester);
      expect(find.text('Guided lessons'), findsOneWidget);
      await tester.tap(find.text('Read the Constitution'));
      await tester.pumpAndSettle();

      expect(find.byType(ConstitutionScreen), findsOneWidget);
      expect(
        find.text('The Constitution of India — as on 1 May 2026'),
        findsOneWidget,
      );
      expect(find.text('INTRODUCTION'), findsOneWidget);
      expect(find.text('The Preamble'), findsOneWidget);
      for (final section in ConstitutionSection.values) {
        expect(find.text(section.title), findsOneWidget);
      }

      await tester.tap(find.text('Constitution'));
      await tester.pumpAndSettle();
      expect(find.byType(SectionCard), findsWidgets);
      expect(find.text('PART III'), findsNothing); // the label keeps case
      expect(find.text('Part III'), findsOneWidget);
      expect(find.text('Omitted'), findsOneWidget); // Part VII, labelled
      await tester.enterText(find.byType(TextField), 'VII');
      await tester.pumpAndSettle();
      expect(find.text('Part III'), findsNothing);
      expect(find.text('Part VII'), findsOneWidget);

      await tester.pageBack();
      await tester.pumpAndSettle();
      await tester.tap(find.text('Schedules'));
      await tester.pumpAndSettle();
      expect(find.text('Schedule X'), findsOneWidget); // the Tenth Schedule
      await tester.pageBack();
      await tester.pumpAndSettle();
      await tester.tap(find.text('Constitution Amendments'));
      await tester.pumpAndSettle();
      expect(
        find.text('Amendment Acts are not in the app yet'),
        findsOneWidget,
      );
    },
  );

  testWidgets(
    'a Part lists its contents, and an Article opens in the reader with '
    'official text, source and explanation kept apart',
    (tester) async {
      await _start(tester, location: AppRoutes.constitutionSection('parts'));
      await tester.tap(find.text('Part III'));
      await tester.pumpAndSettle();
      expect(find.text('Article 21A'), findsOneWidget);

      await tester.tap(find.text('Article 21A'));
      await tester.pumpAndSettle();
      expect(find.byType(ReaderScreen), findsOneWidget);
      expect(find.text('OFFICIAL TEXT'), findsOneWidget);
      expect(find.text('SOURCE'), findsOneWidget);
      expect(
        find.text(
          'EXPLANATION — REVIEWED LEARNING CONTENT, NOT THE OFFICIAL TEXT',
        ),
        findsOneWidget,
      );
      expect(
        find.text('Hypothetical example (not a real case)'),
        findsOneWidget,
      );
      expect(
        find.text('Editorial note: '),
        findsNothing,
      ); // a span, checked below
      expect(find.textContaining('Editorial note'), findsOneWidget);
      expect(find.text('Mentioned in this Article'), findsOneWidget);
      expect(find.byType(ProgressPanel), findsOneWidget);
    },
  );

  testWidgets(
    'an Article with no reviewed explanation says so, and printed page '
    'numbers appear only where printed',
    (tester) async {
      await _start(tester, location: AppRoutes.constitutionArticle('a-21'));
      expect(find.textContaining('has not been reviewed yet'), findsOneWidget);
      expect(
        find.text('PDF pages 52–53 (printed page 21 on PDF 52)'),
        findsOneWidget,
      );
      expect(
        find.textContaining('Fixture note printed in the source.'),
        findsOneWidget,
      );
      await tester.tap(find.text('Article 21A').last);
      await tester.pumpAndSettle();
      expect(find.text('Article 21A'), findsWidgets);
    },
  );

  testWidgets('an omitted Article shows the omission and the source note, no '
      'invented text, no pending explanation and no "Mark as complete"', (
    tester,
  ) async {
    await _start(tester, location: AppRoutes.constitutionArticle('a-238'));
    expect(
      find.text('This Article is printed as omitted in this edition.'),
      findsOneWidget,
    );
    expect(
      find.textContaining('Fixture omission note (w.e.f. 1-11-1956)'),
      findsOneWidget,
    );
    expect(
      find.text(
        'This Article is printed as omitted, so no explanation is written '
        'for it.',
      ),
      findsOneWidget,
    );
    expect(find.textContaining('has not been reviewed yet'), findsNothing);
    expect(find.byType(ProgressPanel), findsNothing);
  });

  testWidgets(
    'searching "21" lists Article 21 first and 21A after it, marked as '
    'another Article with that number',
    (tester) async {
      await _start(tester, location: AppRoutes.constitutionSearch);
      await tester.enterText(find.byType(TextField), '21');
      await tester.pump(const Duration(milliseconds: 350));
      await tester.pumpAndSettle();
      final first = tester.getTopLeft(find.text('Article 21'));
      final second = tester.getTopLeft(find.text('Article 21A'));
      expect(first.dy, lessThan(second.dy));
      expect(find.text('Article number'), findsOneWidget);
      expect(find.text('Another Article with this number'), findsOneWidget);
    },
  );

  testWidgets(
    'offline, a read Article comes from the device copy with its edition '
    'named',
    (tester) async {
      final app = await _start(
        tester,
        location: AppRoutes.constitutionArticle('a-21'),
      );
      expect(find.textContaining('Fixture clause one'), findsOneWidget);
      appRouter(tester).go(AppRoutes.constitution);
      await tester.pumpAndSettle();

      app.api.on('GET', '/constitution/articles/a-21', offline);
      appRouter(tester).go(AppRoutes.constitutionArticle('a-21'));
      await tester.pumpAndSettle();
      expect(find.textContaining('Fixture clause one'), findsOneWidget);
      expect(find.textContaining('You are offline'), findsOneWidget);
      expect(find.textContaining('(edition 2026-05-01)'), findsOneWidget);
    },
  );

  testWidgets(
    'saving the Constitution for offline reading stores every Article',
    (tester) async {
      await _start(tester, location: AppRoutes.constitution);
      await tester.tap(find.text('Save'));
      await tester.pumpAndSettle();
      expect(
        find.text('3 Articles saved on this device for offline reading.'),
        findsOneWidget,
      );
    },
  );

  testWidgets(
    'going from one Article route straight to another loads the new Article '
    '(the router may reuse the reader screen)',
    (tester) async {
      await _start(tester, location: AppRoutes.constitutionArticle('a-21'));
      expect(
        find.textContaining('Fixture clause one', findRichText: true),
        findsOneWidget,
      );
      appRouter(tester).go(AppRoutes.constitutionArticle('a-21a'));
      await tester.pumpAndSettle();
      expect(
        find.textContaining('Fixture text of 21A', findRichText: true),
        findsOneWidget,
      );
      expect(
        find.textContaining('Fixture clause one', findRichText: true),
        findsNothing,
      );
    },
  );

  testWidgets(
    'with large text a section card puts its badge above the words, so long '
    'printed titles keep the full width',
    (tester) async {
      tester.platformDispatcher.textScaleFactorTestValue = 2.0;
      addTearDown(tester.platformDispatcher.clearTextScaleFactorTestValue);
      await _start(
        tester,
        location: AppRoutes.constitutionSection('schedules'),
      );
      final label = find.text('Schedule X');
      final badge = find.text('X');
      expect(label, findsOneWidget);
      expect(
        tester.getBottomLeft(badge).dy,
        lessThan(tester.getTopLeft(label).dy),
      );
    },
  );

  group('Summarize with AI', () {
    Map<String, Object?> summary({
      String language = 'en',
      bool cached = false,
    }) => {
      'article_id': 'a-21',
      'article_number': '21',
      'language': language,
      'label': language == 'en'
          ? 'AI-generated summary — not the official text'
          : 'AI-generated explanation in your language — not an official '
                'translation',
      'omitted': false,
      'meaning': 'Fixture meaning of Article 21.',
      'concerns': 'Every person.',
      'conditions': <String>[],
      'exceptions': ['Only by a procedure established by law.'],
      'clauses': [
        {'ref': '(1)', 'summary': 'Fixture clause summary.'},
      ],
      'unsummarised_clauses': ['(2)'],
      'example': 'Suppose a person is detained ...',
      'source_notices': ['Checked against the printed page: fixture'],
      'text_sha256': 'abc',
      'model': 'fake',
      'generated_at': '2026-11-02T00:00:00+00:00',
      'cached': cached,
    };

    testWidgets(
      'nothing is generated until the tap; the summary is labelled, keeps '
      'its own section, lists uncovered clauses and is not asked for twice',
      (tester) async {
        final app = await _start(
          tester,
          location: AppRoutes.constitutionArticle('a-21'),
        );
        var calls = 0;
        app.api.on('POST', '/constitution/articles/a-21/summary', (request) {
          calls++;
          return json(200, ok(summary()));
        });
        expect(find.text('AI SUMMARY'), findsOneWidget);
        expect(calls, 0);
        await tester.tap(find.text('Summarize with AI'));
        await tester.pumpAndSettle();
        expect(calls, 1);
        expect(
          find.text('AI-generated summary — not the official text'),
          findsOneWidget,
        );
        expect(find.text('Fixture meaning of Article 21.'), findsOneWidget);
        expect(
          find.textContaining('Clauses (2) were not covered'),
          findsOneWidget,
        );
        expect(
          find.text('Hypothetical example (not a real case)'),
          findsWidgets,
        );
        expect(
          find.text('From the source notes (not generated)'),
          findsOneWidget,
        );
        expect(find.text('OFFICIAL TEXT'), findsOneWidget);
        expect(find.text('Summarize with AI'), findsNothing);

        // Leaving and coming back shows it again with no new request.
        appRouter(tester).go(AppRoutes.constitution);
        await tester.pumpAndSettle();
        appRouter(tester).go(AppRoutes.constitutionArticle('a-21'));
        await tester.pumpAndSettle();
        expect(find.text('Fixture meaning of Article 21.'), findsOneWidget);
        expect(calls, 1);
      },
    );

    testWidgets('choosing Hinglish asks for a Hinglish summary', (
      tester,
    ) async {
      final app = await _start(
        tester,
        location: AppRoutes.constitutionArticle('a-21'),
      );
      Object? sent;
      app.api.on('POST', '/constitution/articles/a-21/summary', (request) {
        sent = request.data;
        return json(200, ok(summary(language: 'hinglish', cached: true)));
      });
      await tester.tap(find.text('Hinglish'));
      await tester.pumpAndSettle();
      await tester.tap(find.text('Summarize with AI'));
      await tester.pumpAndSettle();
      expect(sent, {'language': 'hinglish'});
      expect(
        find.textContaining('not an official translation'),
        findsOneWidget,
      );
      expect(find.textContaining('saved earlier'), findsOneWidget);
    });

    for (final (status, code, words) in [
      (429, 'RATE_LIMITED', 'limit has been reached'),
      (503, 'UPSTREAM_UNAVAILABLE', 'unavailable right now'),
      (504, 'AI_UPSTREAM_TIMEOUT', 'took too long'),
    ]) {
      testWidgets('$code says so and offers a retry', (tester) async {
        final app = await _start(
          tester,
          location: AppRoutes.constitutionArticle('a-21'),
        );
        app.api.on(
          'POST',
          '/constitution/articles/a-21/summary',
          (_) => json(status, envelope(code)),
        );
        await tester.tap(find.text('Summarize with AI'));
        await tester.pumpAndSettle();
        expect(find.textContaining(words), findsOneWidget);
        expect(
          find.textContaining('official text above is complete'),
          findsWidgets,
        );
        app.api.on(
          'POST',
          '/constitution/articles/a-21/summary',
          (_) => json(200, ok(summary())),
        );
        await tester.tap(find.text('Try again'));
        await tester.pumpAndSettle();
        expect(find.text('Fixture meaning of Article 21.'), findsOneWidget);
      });
    }

    testWidgets('offline says a summary needs a connection', (tester) async {
      final app = await _start(
        tester,
        location: AppRoutes.constitutionArticle('a-21'),
      );
      app.api.on('POST', '/constitution/articles/a-21/summary', offline);
      await tester.tap(find.text('Summarize with AI'));
      await tester.pumpAndSettle();
      expect(
        find.textContaining("You're offline, so a summary"),
        findsOneWidget,
      );
    });
  });
}
