// The structured reading layouts, the source-defect notice and unit
// explanations — ADR 0019. Every text here is a visible fixture.

import 'package:constitutionx/core/theme/app_theme.dart';
import 'package:constitutionx/features/constitution/domain/constitution.dart';
import 'package:constitutionx/features/constitution/presentation/constitution_text_view.dart';
import 'package:constitutionx/features/constitution/presentation/reader_screen.dart';
import 'package:constitutionx/features/constitution/presentation/structure_view.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

Future<void> _pump(WidgetTester tester, Widget child) => tester.pumpWidget(
  MaterialApp(
    theme: AppTheme.light(),
    home: Scaffold(body: SingleChildScrollView(child: child)),
  ),
);

final _structure = Structure.fromJson({
  'blocks': [
    {'type': 'heading', 'text': 'FIXTURE SCHEDULE'},
    {
      'type': 'paragraph',
      'indent': 0,
      'segments': [
        {'text': '“I, A.B., do'},
        {
          'choices': ['swear in the name of God', 'solemnly affirm'],
        },
        {'text': 'that I will keep the fixture.”'},
      ],
    },
    {
      'type': 'table',
      'columns': ['Sl.', 'Fixture name', 'Area'],
      'rows': [
        {
          'kind': 'group',
          'cells': ['A. _Fixture group_'],
          'pdf_page': 10,
          'repeated_header': null,
        },
        {
          'kind': 'row',
          'cells': ['1.', 'Fixture place[^1]', '1.5'],
          'pdf_page': 10,
          'repeated_header': null,
        },
        {
          'kind': 'row',
          'cells': ['2.', 'Second fixture', '2.5'],
          'pdf_page': 11,
          'repeated_header': '1 2 3',
        },
        {
          'kind': 'total',
          'cells': ['', 'Total', '4.0'],
          'pdf_page': 11,
          'repeated_header': null,
        },
      ],
    },
  ],
  'corrections': ['Fixture word placed with its row (PDF 10).'],
});

void main() {
  testWidgets('an oath shows its stacked alternatives as one choice', (
    tester,
  ) async {
    await _pump(tester, StructuredBlocks(structure: _structure));
    // read aloud as a choice, shown as the printed pair
    expect(
      find.textContaining(
        'either swear in the name of God, or solemnly affirm',
        findRichText: true,
      ),
      findsOneWidget,
    );
    final shown = [
      for (final w in tester.widgetList<RichText>(find.byType(RichText)))
        w.text.toPlainText(includeSemanticsLabels: false),
    ];
    expect(
      shown.where(
        (t) => t.contains('do swear in the name of God / solemnly affirm that'),
      ),
      hasLength(1),
    );
    expect(find.text('FIXTURE SCHEDULE'), findsOneWidget);
  });

  testWidgets(
    'a table keeps cells under columns, captions, page repeats and totals',
    (tester) async {
      await _pump(tester, StructuredBlocks(structure: _structure));
      expect(find.text('Fixture name'), findsOneWidget);
      expect(find.text('Second fixture'), findsOneWidget);
      expect(find.text('A. Fixture group', findRichText: true), findsOneWidget);
      expect(
        find.textContaining('Fixture placenote 1', findRichText: true),
        findsOneWidget,
      );
      expect(
        find.text('PDF page 11, which repeats the column header: 1 2 3'),
        findsOneWidget,
      );
      expect(
        find.textContaining('Editorial layout note', findRichText: true),
        findsOneWidget,
      );
    },
  );

  testWidgets(
    'columns stay in line across a page repeat; deep levels step once',
    (tester) async {
      Map<String, Object?> row(
        String n,
        String name,
        int page,
        String? repeat,
      ) => {
        'kind': 'row',
        'cells': [n, name, '1'],
        'pdf_page': page,
        'repeated_header': repeat,
      };
      final structure = Structure.fromJson({
        'blocks': [
          {
            'type': 'paragraph',
            'indent': 0,
            'segments': [
              {'text': 'Fixture outer'},
            ],
          },
          {
            'type': 'paragraph',
            'indent': 5,
            'segments': [
              {'text': 'Fixture inner'},
            ],
          },
          {
            'type': 'table',
            'columns': ['Sl.', 'Name', 'No.'],
            'rows': [
              row('1.', 'A', 10, null),
              row('2.', 'A much longer fixture name', 11, '1 2 3'),
            ],
          },
        ],
        'corrections': <String>[],
      });
      await _pump(tester, StructuredBlocks(structure: structure));
      double left(String text) =>
          tester.getTopLeft(find.text(text, findRichText: true)).dx;
      expect(left('Fixture inner') - left('Fixture outer'), 20);
      expect(left('A'), left('A much longer fixture name'));
      expect(left('Name'), left('A'));
    },
  );

  testWidgets(
    'on a phone, a two-column table fits the screen and wraps; a table too '
    'wide to fit scrolls sideways and says so',
    (tester) async {
      tester.view
        ..physicalSize = const Size(360, 800)
        ..devicePixelRatio = 1;
      addTearDown(tester.view.reset);
      const long =
          'Fixture territories described at length, as a long cell of a '
          'printed schedule runs on over several lines on a narrow page';
      Structure table(List<String> columns, List<String> cells) =>
          Structure.fromJson({
            'blocks': [
              {
                'type': 'table',
                'columns': columns,
                'rows': [
                  {
                    'kind': 'row',
                    'cells': cells,
                    'pdf_page': 1,
                    'repeated_header': null,
                  },
                ],
              },
            ],
            'corrections': <String>[],
          });
      const hint = 'swipe sideways';
      await _pump(
        tester,
        StructuredBlocks(
          structure: table(['Name', 'Territories'], ['1. Fixture State', long]),
        ),
      );
      expect(find.textContaining(hint), findsNothing);
      final cell = find.text(long, findRichText: true);
      expect(tester.getTopRight(cell).dx, lessThanOrEqualTo(360));
      expect(tester.getSize(cell).height, greaterThan(40)); // wrapped

      await _pump(
        tester,
        StructuredBlocks(
          structure: table(
            ['A', 'B', 'C', 'D', 'E', 'F'],
            [for (var i = 0; i < 6; i++) 'Fixture wide column $i'],
          ),
        ),
      );
      expect(find.textContaining(hint), findsOneWidget);
    },
  );

  testWidgets(
    'with large text, a table that cannot fit without breaking words scrolls '
    'sideways instead of squeezing its columns',
    (tester) async {
      tester.view
        ..physicalSize = const Size(360, 800)
        ..devicePixelRatio = 1;
      addTearDown(tester.view.reset);
      tester.platformDispatcher.textScaleFactorTestValue = 2.0;
      addTearDown(tester.platformDispatcher.clearTextScaleFactorTestValue);
      final structure = Structure.fromJson({
        'blocks': [
          {
            'type': 'table',
            'columns': <String>[],
            'rows': [
              {
                'kind': 'row',
                'cells': ['Fixturenumber', 'Fixtureplacename', 'Fixtureseats'],
                'pdf_page': 1,
                'repeated_header': null,
              },
            ],
          },
        ],
        'corrections': <String>[],
      });
      await _pump(tester, StructuredBlocks(structure: structure));
      expect(find.textContaining('swipe sideways'), findsOneWidget);
      final cell = find.text('Fixtureplacename', findRichText: true);
      // one line: the word was not broken across lines
      expect(
        tester.getSize(cell).height,
        lessThan(2 * tester.getSize(find.text('Fixtureseats')).height),
      );
    },
  );

  testWidgets('the reader can switch to the text as extracted', (tester) async {
    await _pump(
      tester,
      OfficialTextBlock(
        text:
            'FIXTURE SCHEDULE\n“I, A.B., do swear in the name of God that\nsolemnly affirm',
        layout: 'structured',
        structure: _structure,
      ),
    );
    expect(find.text('Second fixture'), findsOneWidget);
    await tester.tap(find.text('As extracted'));
    await tester.pumpAndSettle();
    expect(find.text('Second fixture'), findsNothing);
    expect(
      find.textContaining('solemnly affirm', findRichText: true),
      findsWidgets,
    );
    expect(find.byType(SelectionArea), findsWidgets);
  });

  testWidgets('a source gap is shown beside the text, never in it', (
    tester,
  ) async {
    final gap = SourceGap.fromJson({
      'pdf_pages': [211, 212],
      'printed_before': 'Fixture words before',
      'printed_after': 'Fixture words after',
      'witnesses': [
        {
          'publication': 'Fixture official edition',
          'edition': '2024',
          'sha256': 'abc',
          'pdf_page': 384,
          'url': 'https://example.invalid',
          'text': 'fixture missing words',
        },
      ],
      'status': 'proposed_correction_awaiting_review',
      'note': 'The fixture edition leaves these words out.',
    });
    await _pump(tester, SourceGapNotice(gaps: [gap]));
    expect(
      find.text('Source defect: words missing in this edition'),
      findsOneWidget,
    );
    expect(find.textContaining('fixture missing words'), findsOneWidget);
    expect(find.textContaining('awaiting review'), findsOneWidget);
  });

  testWidgets('a gap kept as printed says so and inserts nothing', (
    tester,
  ) async {
    final gap = SourceGap.fromJson({
      'pdf_pages': [211, 212],
      'printed_before': 'Fixture words before',
      'printed_after': 'Fixture words after',
      'witnesses': <Object>[],
      'status': 'kept_as_printed',
      'note': 'The fixture edition leaves these words out.',
    });
    await _pump(tester, SourceGapNotice(gaps: [gap]));
    expect(find.textContaining('Kept as printed'), findsOneWidget);
    expect(find.textContaining('awaiting review'), findsNothing);
  });

  testWidgets('a unit explanation shows its sections', (tester) async {
    final explanation = Explanation.fromJson({
      'unit_id': 'u-1',
      'language': 'en',
      'version': 1,
      'verification_status': 'verified',
      'reviewed_at': null,
      'body': {
        'goal': 'Fixture goal for a Schedule.',
        'explanation': 'Fixture explanation of a Schedule.',
        'who': ['Fixture body'],
        'conditions': ['Fixture condition'],
        'example': null,
        'connections': [],
        'recap': 'Fixture recap.',
        'sections': [
          {'heading': 'Fixture paragraphs 1–2', 'explanation': 'Fixture part.'},
        ],
      },
    });
    expect(explanation.unitId, 'u-1');
    await _pump(tester, ExplanationCard(value: explanation));
    expect(find.text('Fixture paragraphs 1–2'), findsOneWidget);
    expect(find.text('Fixture part.'), findsOneWidget);
  });
}
