/// The REQ-CNT-010 `official_text` form, parsed — ADR 0012 (A3); H5.
///
/// The text is the Article as printed: one paragraph per line; italic runs as
/// `_…_`; footnote and pending-amendment markers as `[^n]`, first appearing in
/// the order 1…k; then, after a line `---`, one `[^n]: <note>` per note. An
/// omitted Article is just its omission note, in the same form.
///
/// Parsing only finds where each run starts and ends. It never trims,
/// re-wraps, normalises or corrects a character (printed misprints and quotes
/// included), and [OfficialText.toSource] rebuilds the input exactly from the
/// parsed form — the proof that nothing was lost. Text that does not conform
/// is refused with a [FormatException] rather than half-rendered; the server
/// refuses it too, so it can only reach the app through a defect.
library;

/// One run of a paragraph or note: printed words, or a note marker.
sealed class OfficialRun {
  const OfficialRun({required this.italic});

  /// Inside an `_…_` run as printed.
  final bool italic;
}

/// Printed words, exactly as served. May be empty only where the source has
/// an empty run (a line opening or closing on `_`).
final class OfficialWords extends OfficialRun {
  const OfficialWords(this.text, {required super.italic});

  final String text;
}

/// A `[^n]` footnote or pending-amendment marker: not printed words, and not
/// something to tap, but a pointer to note [number].
final class OfficialNoteMarker extends OfficialRun {
  const OfficialNoteMarker(this.number, {required super.italic});

  final int number;
}

/// Note [number] as printed, after the `[^n]: ` that introduces it.
final class OfficialNote {
  const OfficialNote(this.number, this.runs);

  final int number;
  final List<OfficialWords> runs;
}

final class OfficialText {
  const OfficialText._(this.paragraphs, this.notes);

  /// Parses [source]. Throws [FormatException] if it is not in the
  /// REQ-CNT-010 form.
  factory OfficialText.parse(String source) {
    final separator = source.indexOf(notesSeparator);
    final body = separator < 0 ? source : source.substring(0, separator);
    final paragraphs = [
      for (final (index, line) in body.split('\n').indexed)
        _line(line, 'paragraph ${index + 1}', markers: true),
    ];
    final notes = separator < 0
        ? const <OfficialNote>[]
        : [
            for (final (index, line)
                in source
                    .substring(separator + notesSeparator.length)
                    .split('\n')
                    .indexed)
              _note(line, index + 1),
          ];
    final order = <int>[];
    for (final run in paragraphs.expand((runs) => runs)) {
      if (run is OfficialNoteMarker && !order.contains(run.number)) {
        order.add(run.number);
      }
    }
    for (final (index, number) in order.indexed) {
      if (number != index + 1) {
        throw const FormatException('markers do not first appear as 1…k');
      }
    }
    if (order.length != notes.length) {
      throw const FormatException('markers and notes do not match');
    }
    return OfficialText._(paragraphs, notes);
  }

  /// The line between the body and the notes.
  static const notesSeparator = '\n---\n';

  static final _marker = RegExp(r'\[\^([1-9][0-9]*)\]');
  static final _noteOpening = RegExp(r'^\[\^([1-9][0-9]*)\]: ');

  /// One run list per printed paragraph, in order.
  final List<List<OfficialRun>> paragraphs;

  /// The notes, in order: note n is `notes[n - 1]`.
  final List<OfficialNote> notes;

  /// The note a marker points to.
  OfficialNote noteFor(OfficialNoteMarker marker) => notes[marker.number - 1];

  /// The served text, rebuilt from the parsed form.
  String toSource() {
    final body = paragraphs.map(_lineSource).join('\n');
    if (notes.isEmpty) return body;
    final lines = [
      for (final note in notes) '[^${note.number}]: ${_lineSource(note.runs)}',
    ];
    return '$body$notesSeparator${lines.join('\n')}';
  }

  /// Splits [line] into runs. Every `_` toggles italics, so each segment
  /// between them is a run of its own — kept even when empty, so that
  /// [toSource] can put every `_` back where it was.
  static List<OfficialRun> _line(
    String line,
    String where, {
    required bool markers,
  }) {
    if (line.isEmpty) throw FormatException('$where is empty');
    if (line == '---') throw FormatException("$where is a stray '---'");
    final segments = line.split('_');
    if (segments.length.isEven) {
      throw FormatException('$where has unbalanced italics');
    }
    final runs = <OfficialRun>[];
    for (final (index, segment) in segments.indexed) {
      final italic = index.isOdd;
      final start = runs.length;
      var at = 0;
      for (final match
          in markers ? _marker.allMatches(segment) : const <RegExpMatch>[]) {
        if (match.start > at) {
          runs.add(
            OfficialWords(segment.substring(at, match.start), italic: italic),
          );
        }
        runs.add(OfficialNoteMarker(int.parse(match[1]!), italic: italic));
        at = match.end;
      }
      if (at < segment.length || runs.length == start) {
        runs.add(OfficialWords(segment.substring(at), italic: italic));
      }
    }
    return runs;
  }

  static OfficialNote _note(String line, int number) {
    final opening = _noteOpening.firstMatch(line);
    if (opening == null || int.parse(opening[1]!) != number) {
      throw FormatException("note $number is not '[^$number]: <note>'");
    }
    final runs = _line(
      line.substring(opening.end),
      'note $number',
      markers: false,
    );
    return OfficialNote(number, runs.cast<OfficialWords>());
  }

  static String _lineSource(List<OfficialRun> runs) {
    final line = StringBuffer();
    var italic = false;
    for (final run in runs) {
      if (run.italic != italic) line.write('_');
      italic = run.italic;
      line.write(switch (run) {
        OfficialWords(:final text) => text,
        OfficialNoteMarker(:final number) => '[^$number]',
      });
    }
    // A parsed line always ends outside italics: _line refuses an odd `_`.
    return line.toString();
  }
}
