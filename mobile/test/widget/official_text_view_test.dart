// The official-text renderer — REQ-CNT-010, REQ-A11Y-003, REQ-A11Y-004,
// REQ-A11Y-005; ADR 0012 (A3, mobile contract).
//
// On the committed Part III texts: one block per printed paragraph and note,
// whose visible characters are the served line with only the form's markup
// turned into typography; italics in italics; markers raised, read as
// "note n" and never tappable; omitted Articles shown as their note alone.
// Text not in the form is shown verbatim, never dropped and never a crash.

import 'package:constitutionx/core/theme/app_theme.dart';
import 'package:constitutionx/features/articles/domain/official_text.dart';
import 'package:constitutionx/features/articles/presentation/official_text_view.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

import '../support/part_iii_texts.dart';

const _raised = '⁰¹²³⁴⁵⁶⁷⁸⁹';

Future<void> _pump(
  WidgetTester tester,
  String text, {
  double textScale = 1.0,
}) async {
  await tester.pumpWidget(
    MaterialApp(
      theme: AppTheme.light(),
      home: MediaQuery(
        data: MediaQueryData(textScaler: TextScaler.linear(textScale)),
        child: Scaffold(
          body: SingleChildScrollView(child: OfficialTextView(text: text)),
        ),
      ),
    ),
  );
}

/// The blocks rendered, in order: each one's visible characters.
List<String> _blocks(WidgetTester tester) => [
  for (final text in tester.widgetList<Text>(
    find.descendant(
      of: find.byType(OfficialTextView),
      matching: find.byType(Text),
    ),
  ))
    text.textSpan?.toPlainText(includeSemanticsLabels: false) ?? text.data!,
];

/// Every leaf span rendered.
List<TextSpan> _spans(WidgetTester tester) {
  final spans = <TextSpan>[];
  for (final text in tester.widgetList<Text>(find.byType(Text))) {
    text.textSpan?.visitChildren((span) {
      if (span is TextSpan && span.text != null) spans.add(span);
      return true;
    });
  }
  return spans;
}

String _raise(String digits) =>
    [for (final d in digits.codeUnits) _raised[d - 0x30]].join();

/// What a served line should look like: `_` gone, `[^n]` raised.
String _shown(String line) => line
    .replaceAll('_', '')
    .replaceAllMapped(RegExp(r'\[\^(\d+)\]'), (m) => _raise(m[1]!));

/// What the whole served text should look like, block by block.
List<String> _expected(String text) {
  final [body, ...rest] = text.split(OfficialText.notesSeparator);
  return [
    for (final line in body.split('\n')) _shown(line),
    if (rest.isNotEmpty)
      for (final note in rest.single.split('\n'))
        _shown(
          note.replaceFirstMapped(
            RegExp(r'^\[\^(\d+)\]: '),
            (m) => '[^${m[1]}] ',
          ),
        ),
  ];
}

void main() {
  testWidgets('every committed Article renders each printed paragraph and '
      'note, character for character', (tester) async {
    for (final MapEntry(key: number, value: text) in partIIITexts.entries) {
      await _pump(tester, text);

      expect(_blocks(tester), _expected(text), reason: 'Article $number');
      expect(tester.takeException(), isNull, reason: 'Article $number');
    }
  });

  testWidgets('italic runs are italic, and only they are (Article 15)', (
    tester,
  ) async {
    await _pump(tester, partIIITexts['15']!);

    final italic = [
      for (final span in _spans(tester))
        if (span.style?.fontStyle == FontStyle.italic) span.text,
    ];
    expect(italic, ['g', 'g', '(a)', '(b)', 'Explanation']);
  });

  testWidgets('markers are raised, read as "note n", and never tap targets '
      '(REQ-A11Y-003, REQ-A11Y-004)', (tester) async {
    final handle = tester.ensureSemantics();
    await _pump(tester, partIIITexts['15']!);

    final markers = [
      for (final span in _spans(tester))
        if (span.semanticsLabel != null) (span.text, span.semanticsLabel),
    ];
    // Three in the body, then each note opened by its own number.
    expect(markers, [
      for (final n in [1, 2, 3, 1, 2, 3]) (_raise('$n'), 'note $n'),
    ]);
    expect(_spans(tester).map((s) => s.recognizer), everyElement(isNull));
    expect(
      find.descendant(
        of: find.byType(OfficialTextView),
        matching: find.byWidgetPredicate(
          (w) => w is GestureDetector || w is InkWell,
        ),
      ),
      findsNothing,
    );
    expect(
      find.bySemanticsLabel(RegExp(r'note 2\[\(5\) Nothing')),
      findsOneWidget,
    );
    handle.dispose();
  });

  testWidgets('the notes follow a rule, each matched to its marker', (
    tester,
  ) async {
    await _pump(tester, partIIITexts['13']!);

    expect(find.byType(Divider), findsOneWidget);
    final blocks = _blocks(tester);
    expect(blocks[5], startsWith('${_raise('1')}[(4) Nothing'));
    expect(blocks.last, startsWith('${_raise('1')} Ins. by the Constitution'));
  });

  testWidgets('pending-amendment notes render as notes after the rule, each '
      'matched to its marker (Article 22)', (tester) async {
    final handle = tester.ensureSemantics();
    final text = partIIITexts['22']!;
    final [body, notesText] = text.split(OfficialText.notesSeparator);
    final notes = notesText.split('\n');
    // As committed: five notes, every one a pending amendment.
    expect(notes, hasLength(5));
    expect(notes, everyElement(contains('shall stand')));
    await _pump(tester, text);

    final paragraphs = body.split('\n').length;
    final blocks = _blocks(tester);
    final texts = tester
        .widgetList<Text>(
          find.descendant(
            of: find.byType(OfficialTextView),
            matching: find.byType(Text),
          ),
        )
        .toList();
    final textTheme = Theme.of(
      tester.element(find.byType(OfficialTextView)),
    ).textTheme;
    expect(find.byType(Divider), findsOneWidget);
    expect(blocks, hasLength(paragraphs + notes.length));
    for (final (index, note) in notes.indexed) {
      final n = index + 1;
      // A note, not body text: after the rule, in the note style, opened by
      // its raised number.
      expect(
        blocks[paragraphs + index],
        _shown(note.replaceFirst('[^$n]: ', '[^$n] ')),
      );
      expect(
        texts[paragraphs + index].style?.fontSize,
        textTheme.bodySmall?.fontSize,
      );
      // Its marker, raised in the body: the two are paired by number.
      expect(body, contains('[^$n]'));
      expect(
        blocks.take(paragraphs).where((b) => b.contains(_raise('$n'))),
        isNotEmpty,
      );
      expect(find.bySemanticsLabel(RegExp('^note $n ')), findsOneWidget);
    }
    expect(texts.first.style?.fontSize, textTheme.bodyLarge?.fontSize);
    expect(textTheme.bodySmall?.fontSize, isNot(textTheme.bodyLarge?.fontSize));
    handle.dispose();
  });

  testWidgets('a text without notes has no rule', (tester) async {
    await _pump(tester, partIIITexts['12']!);

    expect(find.byType(Divider), findsNothing);
    expect(_blocks(tester), hasLength(1));
  });

  testWidgets('an omitted Article shows its omission note and nothing more', (
    tester,
  ) async {
    for (final number in omittedPartIII) {
      final text = partIIITexts[number]!;
      await _pump(tester, text);

      expect(_blocks(tester), _expected(text), reason: number);
    }
    await _pump(tester, partIIITexts['31']!);
    expect(_blocks(tester), [
      _shown(partIIITexts['31']!),
    ]); // one block, no rule, no added words
    expect(find.byType(Divider), findsNothing);
  });

  testWidgets('printed quotes and spelling are shown untouched', (
    tester,
  ) async {
    await _pump(tester, partIIITexts['35']!);
    expect(
      _blocks(tester).where((b) => b.contains('"law in force\'\' has')),
      hasLength(1),
    );

    await _pump(tester, partIIITexts['13']!);
    expect(_blocks(tester)[3], contains('“law” includes'));

    const misprint = '12X. Fixture heading.—Dehlii, as printed;  twice.';
    await _pump(tester, misprint);
    expect(_blocks(tester), [misprint]);
  });

  testWidgets('text not in the form is shown verbatim, and nothing breaks', (
    tester,
  ) async {
    for (final malformed in [
      'Fixture _unbalanced',
      'Fixture[^1] without its note',
      'Fixture\n\nwith an empty paragraph',
      'Fixture\n---',
    ]) {
      await _pump(tester, malformed);

      expect(tester.takeException(), isNull, reason: malformed);
      expect(_blocks(tester), [malformed], reason: malformed);
    }
  });

  testWidgets('the longest Article is usable at 200% text (REQ-A11Y-005)', (
    tester,
  ) async {
    final longest = partIIITexts.values.reduce(
      (a, b) => a.length >= b.length ? a : b,
    );
    await _pump(tester, longest, textScale: 2.0);

    expect(tester.takeException(), isNull);
    expect(_blocks(tester), _expected(longest));
  });

  test('superscript digits cover every number', () {
    expect(OfficialTextView.superscript(1), '¹');
    expect(OfficialTextView.superscript(10), '¹⁰');
    expect(OfficialTextView.superscript(7), _raise('7'));
  });
}
