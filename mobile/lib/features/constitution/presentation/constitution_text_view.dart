/// Official text with its printed nesting — REQ-CNT-010, REQ-A11Y-003/004;
/// ADR 0012 (A3), ADR 0019.
///
/// The text is parsed exactly as `OfficialTextView` parses it: nothing is
/// added, dropped or corrected. What this adds is layout the extraction
/// recorded beside the text: each paragraph's indent level (clause, sub-clause,
/// item), so a reader sees `(a)` under `(1)` as printed, and a text size the
/// reader chooses. A table or form kept line by line is shown line by line, in
/// a horizontally scrollable block so long rows are never cut.
///
/// A note the extraction wrote because the source prints a marker with no
/// note is editorial, and looks it: labelled "Editorial note", in a different
/// style from the official notes.
library;

import 'package:flutter/material.dart';

import '../../../core/theme/app_colors.dart';
import '../../../core/theme/app_spacing.dart';
import '../../articles/domain/official_text.dart';
import '../domain/constitution.dart';
import 'structure_view.dart';

class ConstitutionTextView extends StatelessWidget {
  const ConstitutionTextView({
    required this.text,
    this.indents,
    this.lineLayout = false,
    this.scale = 1.0,
    this.structure,
    super.key,
  });

  /// When given, the body is shown in this reading layout (the printed notes
  /// stay as they are).
  final Structure? structure;

  /// `official_text` exactly as served.
  final String text;

  /// One indent level per paragraph (or line), when the extraction knew it.
  final List<int>? indents;

  /// A table or form kept one printed line per text line.
  final bool lineLayout;

  /// The reader's text size, as a multiple of the body size.
  final double scale;

  static const _indentStep = 20.0;
  static const _editorial = '[Editorial:';

  @override
  Widget build(BuildContext context) {
    final OfficialText parsed;
    try {
      parsed = OfficialText.parse(text);
    } on FormatException {
      return SelectableText(text, style: Theme.of(context).textTheme.bodyLarge);
    }
    final colors = AppColors.of(context);
    final theme = Theme.of(context).textTheme;
    final body = theme.bodyLarge?.copyWith(
      fontSize: (theme.bodyLarge?.fontSize ?? 16) * scale,
      height: 1.5,
    );
    final noteStyle = theme.bodySmall?.copyWith(
      fontSize: (theme.bodySmall?.fontSize ?? 12) * scale,
      color: colors.onSurfaceVariant,
      height: 1.4,
    );
    final levels = indents;
    final aligned = levels != null && levels.length == parsed.paragraphs.length;
    final paragraphs = <Widget>[
      for (final (index, runs) in parsed.paragraphs.indexed)
        Padding(
          padding: EdgeInsets.only(
            left: aligned ? levels[index] * _indentStep : 0,
            bottom: lineLayout ? AppSpacing.xxs : AppSpacing.sm,
          ),
          child: Text.rich(
            TextSpan(children: [for (final run in runs) _span(run)]),
            style: body,
          ),
        ),
    ];
    return SelectionArea(
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          if (structure != null)
            StructuredBlocks(structure: structure!, scale: scale)
          else if (lineLayout)
            SingleChildScrollView(
              scrollDirection: Axis.horizontal,
              child: ConstrainedBox(
                constraints: BoxConstraints(
                  minWidth: MediaQuery.sizeOf(context).width - 32,
                ),
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: paragraphs,
                ),
              ),
            )
          else
            ...paragraphs,
          if (parsed.notes.isNotEmpty) ...[
            Divider(color: colors.outline, height: AppSpacing.lg),
            Semantics(
              header: true,
              child: Text(
                'Notes printed in the source',
                style: theme.labelMedium,
              ),
            ),
            const SizedBox(height: AppSpacing.xs),
            for (final note in parsed.notes) _note(context, note, noteStyle),
          ],
        ],
      ),
    );
  }

  Widget _note(BuildContext context, OfficialNote note, TextStyle? style) {
    final words = note.runs.map((r) => r.text).join();
    final editorial = words.startsWith(_editorial);
    final colors = AppColors.of(context);
    if (editorial) {
      return Padding(
        padding: const EdgeInsets.only(bottom: AppSpacing.xs),
        child: Container(
          padding: const EdgeInsets.all(AppSpacing.xs),
          decoration: BoxDecoration(
            border: Border.all(color: colors.outline),
            borderRadius: BorderRadius.circular(8),
          ),
          child: Text.rich(
            TextSpan(
              children: [
                TextSpan(text: '${_superscript(note.number)} '),
                const TextSpan(
                  text: 'Editorial note: ',
                  style: TextStyle(fontWeight: FontWeight.w600),
                ),
                TextSpan(
                  text: words
                      .substring(_editorial.length)
                      .replaceFirst(RegExp(r'\]$'), '')
                      .trim(),
                  style: const TextStyle(fontStyle: FontStyle.italic),
                ),
              ],
            ),
            style: style,
          ),
        ),
      );
    }
    return Padding(
      padding: const EdgeInsets.only(bottom: AppSpacing.xs),
      child: Text.rich(
        TextSpan(
          children: [
            TextSpan(
              text: _superscript(note.number),
              semanticsLabel: 'note ${note.number}',
            ),
            const TextSpan(text: ' '),
            for (final run in note.runs) _span(run),
          ],
        ),
        style: style,
      ),
    );
  }

  static InlineSpan _span(OfficialRun run) => switch (run) {
    OfficialWords(:final text, :final italic) => TextSpan(
      text: text,
      style: italic ? const TextStyle(fontStyle: FontStyle.italic) : null,
    ),
    OfficialNoteMarker(:final number) => TextSpan(
      text: _superscript(number),
      semanticsLabel: 'note $number',
    ),
  };
}

const _raised = '⁰¹²³⁴⁵⁶⁷⁸⁹';

/// [number] in superscript digits, as `OfficialTextView` writes markers.
String _superscript(int number) =>
    [for (final digit in '$number'.codeUnits) _raised[digit - 0x30]].join();

/// The official text, in its reading layout when it has one, with a switch to
/// the text as extracted, line by line.
class OfficialTextBlock extends StatefulWidget {
  const OfficialTextBlock({
    required this.text,
    required this.layout,
    this.indents,
    this.structure,
    this.scale = 1.0,
    super.key,
  });

  final String text;
  final String layout;
  final List<int>? indents;
  final Structure? structure;
  final double scale;

  @override
  State<OfficialTextBlock> createState() => _OfficialTextBlockState();
}

class _OfficialTextBlockState extends State<OfficialTextBlock> {
  bool _asExtracted = false;

  @override
  Widget build(BuildContext context) {
    final structure = widget.structure;
    if (structure == null) {
      return ConstitutionTextView(
        text: widget.text,
        indents: widget.indents,
        lineLayout: widget.layout == 'lines',
        scale: widget.scale,
      );
    }
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        Align(
          alignment: Alignment.centerLeft,
          child: SegmentedButton<bool>(
            segments: const [
              ButtonSegment(value: false, label: Text('Reading layout')),
              ButtonSegment(value: true, label: Text('As extracted')),
            ],
            selected: {_asExtracted},
            showSelectedIcon: false,
            onSelectionChanged: (value) =>
                setState(() => _asExtracted = value.first),
          ),
        ),
        const SizedBox(height: AppSpacing.xs),
        ConstitutionTextView(
          text: widget.text,
          lineLayout: true,
          scale: widget.scale,
          structure: _asExtracted ? null : structure,
        ),
      ],
    );
  }
}
