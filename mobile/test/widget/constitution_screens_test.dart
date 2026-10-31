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
}
