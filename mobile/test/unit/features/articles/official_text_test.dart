// The REQ-CNT-010 official-text form — ADR 0012 (A3); H5.
//
// Proven on all 30 committed Part III texts: each parses, its paragraphs and
// notes are exactly the printed lines, every marker finds its note, and the
// parsed form rebuilds the served text byte for byte — so parsing alters
// nothing. Small synthetic fixtures pin the edge cases, and every malformed
// shape is refused with a FormatException rather than a crash.

import 'package:constitutionx/features/articles/domain/official_text.dart';
import 'package:flutter_test/flutter_test.dart';

import '../../../support/part_iii_texts.dart';

final _markerPattern = RegExp(r'\[\^(\d+)\]');

List<String> _bodyLines(String text) =>
    text.split(OfficialText.notesSeparator).first.split('\n');

String _plain(List<OfficialRun> runs) => [
  for (final run in runs)
    switch (run) {
      OfficialWords(:final text) => text,
      OfficialNoteMarker(:final number) => '[^$number]',
    },
].join();

List<(String, bool)> _words(List<OfficialRun> runs) => [
  for (final run in runs)
    if (run case OfficialWords(:final text, :final italic)) (text, italic),
];

void main() {
  group('the committed Part III texts', () {
    test('are all 30, 3 of them omitted', () {
      expect(partIIITexts, hasLength(30));
      expect(omittedPartIII, {'31', '31D', '32A'});
    });

    for (final MapEntry(key: number, value: text) in partIIITexts.entries) {
      test('Article $number parses, and rebuilds byte for byte', () {
        final parsed = OfficialText.parse(text);

        expect(parsed.toSource(), text);
        expect(parsed.toSource().codeUnits, text.codeUnits);

        // Paragraphs are exactly the printed lines, markup aside.
        final lines = _bodyLines(text);
        expect(parsed.paragraphs, hasLength(lines.length));
        for (final (index, runs) in parsed.paragraphs.indexed) {
          expect(_plain(runs), lines[index].replaceAll('_', ''));
        }

        // Every marker finds its note, and every note is used.
        final markers = {
          for (final runs in parsed.paragraphs)
            for (final run in runs)
              if (run is OfficialNoteMarker) run.number,
        };
        expect(markers, {for (final note in parsed.notes) note.number});
        for (final (index, note) in parsed.notes.indexed) {
          expect(note.number, index + 1);
        }
      });
    }

    test('Article 15: italics, three markers and their notes', () {
      final parsed = OfficialText.parse(partIIITexts['15']!);
      final italics = [
        for (final runs in parsed.paragraphs)
          for (final (text, italic) in _words(runs))
            if (italic) text,
      ];

      expect(italics, ['g', 'g', '(a)', '(b)', 'Explanation']);
      expect(parsed.paragraphs, hasLength(11));
      final marker = parsed.paragraphs[6].first as OfficialNoteMarker;
      expect(marker.number, 2);
      expect(_plain(parsed.noteFor(marker).runs), startsWith('Ins. by'));
      expect(parsed.notes.map((n) => n.number), [1, 2, 3]);
    });

    test('notes keep their own italics (Article 19, note 3)', () {
      final note = OfficialText.parse(partIIITexts['19']!).notes[2];

      expect(_words(note.runs).where((w) => w.$2).map((w) => w.$1), [
        'f',
        'ibid',
      ]);
    });

    test('an omitted Article is its omission note and nothing more '
        '(31, 31D, 32A)', () {
      for (final number in omittedPartIII) {
        final text = partIIITexts[number]!;
        final parsed = OfficialText.parse(text);

        expect(parsed.paragraphs, hasLength(1), reason: number);
        expect(_plain(parsed.paragraphs.single), contains('—Omitted by'));
        expect(parsed.toSource(), text, reason: number);
      }
      // Article 31D's italics as printed, odd runs included: "Act," and
      // ", s" are italic, "1977" is not.
      final words = _words(
        OfficialText.parse(partIIITexts['31D']!).paragraphs.single,
      );
      expect(words.where((w) => w.$2).map((w) => w.$1), [
        'Saving of laws in respect of anti-national activities.',
        '—Omitted by the Constitution',
        'Forty-third Amendment',
        'Act,',
        ', s',
        'w.e.f.',
      ]);
    });

    test('printed quotes are kept exactly: curly in 13, two apostrophes in '
        '35', () {
      expect(
        _plain(OfficialText.parse(partIIITexts['13']!).paragraphs[3]),
        contains('“law” includes'),
      );
      final article35 = OfficialText.parse(partIIITexts['35']!).paragraphs;
      expect(
        article35.map(_plain).where((p) => p.contains('"law in force\'\' has')),
        hasLength(1),
      );
    });
  });

  group('the form, on synthetic fixtures', () {
    test(
      'every _ toggles italics, and empty runs are kept for the rebuild',
      () {
        const text = '_a_ b _c_';
        final parsed = OfficialText.parse(text);

        expect(_words(parsed.paragraphs.single), [
          ('', false),
          ('a', true),
          (' b ', false),
          ('c', true),
          ('', false),
        ]);
        expect(parsed.toSource(), text);
      },
    );

    test('a marker inside italics stays italic, and rebuilds there', () {
      const text = 'x _y[^1] z_\n---\n[^1]: Note.';
      final runs = OfficialText.parse(text).paragraphs.single;

      expect(
        runs[2],
        isA<OfficialNoteMarker>().having((m) => m.italic, 'italic', isTrue),
      );
      expect(OfficialText.parse(text).toSource(), text);
    });

    test('a marker may repeat; a note body is words, never markers', () {
      const text = 'a[^1] b[^1]\n---\n[^1]: See [^2] as printed.';
      final parsed = OfficialText.parse(text);

      expect(_plain(parsed.notes.single.runs), 'See [^2] as printed.');
      expect(parsed.toSource(), text);
    });

    test('nothing is trimmed or normalised', () {
      const text = ' Lead,  doubled spaces and a tab\t, kept. ';
      expect(OfficialText.parse(text).toSource(), text);
      expect(_plain(OfficialText.parse(text).paragraphs.single), text);
    });

    test('a marker with a leading zero is printed text, not a marker', () {
      final runs = OfficialText.parse('a[^01]').paragraphs.single;
      expect(runs.whereType<OfficialNoteMarker>(), isEmpty);
    });
  });

  group('text not in the form is refused, never half-parsed', () {
    final cases = <String, String>{
      'an empty text': '',
      'an empty paragraph': 'a\n\nb',
      'unbalanced italics': 'a _b',
      'unbalanced italics in a note': 'a[^1]\n---\n[^1]: _b',
      'a marker without its note': 'a[^1]',
      'a note without its marker': 'a\n---\n[^1]: b',
      'markers out of order': 'a[^2] b[^1]\n---\n[^1]: x\n[^2]: y',
      'notes misnumbered': 'a[^1] b[^2]\n---\n[^2]: x\n[^1]: y',
      'a separator with no notes': 'a\n---\n',
      'a trailing separator': 'a\n---',
      'a note not in the form': 'a[^1]\n---\n[^1] b',
      'an empty note': 'a[^1]\n---\n[^1]: ',
      'a second separator': 'a[^1]\n---\n[^1]: b\n---\nc',
    };
    for (final MapEntry(key: name, value: text) in cases.entries) {
      test(name, () {
        expect(() => OfficialText.parse(text), throwsFormatException);
      });
    }

    test('the committed texts never contain a marker the form would miss', () {
      for (final text in partIIITexts.values) {
        final body = text.split(OfficialText.notesSeparator).first;
        final markers = OfficialText.parse(text).paragraphs
            .expand((runs) => runs)
            .whereType<OfficialNoteMarker>()
            .length;
        expect(markers, _markerPattern.allMatches(body).length);
      }
    });
  });
}
