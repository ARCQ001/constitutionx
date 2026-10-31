/// The reading layout of an oath form, a table or a list — ADR 0019.
///
/// A [Structure] carries exactly the official text's words, arranged as the
/// page shows them: an oath's stacked alternatives as one choice in the
/// sentence, a table's cells under their columns (with the header a new page
/// repeats, group captions and totals), a list's entries one per line. It is a
/// reading aid beside the official text, never a new text: everything is
/// selectable, and the reader can switch to the text as extracted, line by
/// line. A word the layout places with the row it belongs to rather than where
/// the page prints it is listed below, labelled as an editorial layout note.
library;

import 'package:flutter/material.dart';

import '../../../core/theme/app_colors.dart';
import '../../../core/theme/app_spacing.dart';
import '../domain/constitution.dart';

class StructuredBlocks extends StatelessWidget {
  const StructuredBlocks({
    required this.structure,
    this.scale = 1.0,
    super.key,
  });

  final Structure structure;
  final double scale;

  static const _indentStep = 20.0;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context).textTheme;
    final colors = AppColors.of(context);
    final body = theme.bodyLarge?.copyWith(
      fontSize: (theme.bodyLarge?.fontSize ?? 16) * scale,
      height: 1.5,
    );
    // Indents are the page's own levels (Appendix I prints 0, 2, 4 and 5);
    // each distinct level steps in once, so nesting keeps its order without
    // pushing the text across a phone's width.
    final levels = <int>{
      for (final block in structure.blocks)
        if (block is StructureParagraph) block.indent,
    }.toList()..sort();
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        for (final block in structure.blocks)
          switch (block) {
            StructureHeading(:final text) => Padding(
              padding: const EdgeInsets.only(bottom: AppSpacing.xs),
              child: Semantics(
                header: true,
                child: Text.rich(
                  TextSpan(children: inlineSpans(text)),
                  style: body?.copyWith(fontWeight: FontWeight.w600),
                  textAlign: TextAlign.center,
                ),
              ),
            ),
            StructureParagraph(:final parts, :final indent) => Padding(
              padding: EdgeInsets.only(
                left: levels.indexOf(indent) * _indentStep,
                bottom: AppSpacing.sm,
              ),
              child: Text.rich(
                TextSpan(
                  children: [for (final part in parts) ..._part(part, colors)],
                ),
                style: body,
              ),
            ),
            StructureTable() => Padding(
              padding: const EdgeInsets.only(bottom: AppSpacing.md),
              child: _TableView(table: block, style: body),
            ),
          },
        for (final note in structure.corrections)
          Padding(
            padding: const EdgeInsets.only(bottom: AppSpacing.xs),
            child: Text.rich(
              TextSpan(
                children: [
                  const TextSpan(
                    text: 'Editorial layout note: ',
                    style: TextStyle(fontWeight: FontWeight.w600),
                  ),
                  TextSpan(
                    text: note,
                    style: const TextStyle(fontStyle: FontStyle.italic),
                  ),
                ],
              ),
              style: theme.bodySmall?.copyWith(color: colors.onSurfaceVariant),
            ),
          ),
      ],
    );
  }

  static List<InlineSpan> _part(StructurePart part, AppColorScheme colors) {
    final choices = part.choices;
    if (choices == null) return inlineSpans(part.text ?? '');
    return [
      const TextSpan(text: ' '),
      TextSpan(
        text: choices.join(' / '),
        semanticsLabel: 'either ${choices.join(', or ')}',
        style: TextStyle(
          backgroundColor: colors.primary.withValues(alpha: 0.12),
          fontWeight: FontWeight.w600,
        ),
      ),
      const TextSpan(text: ' '),
    ];
  }
}

class _TableView extends StatelessWidget {
  const _TableView({required this.table, required this.style});

  final StructureTable table;
  final TextStyle? style;

  @override
  Widget build(BuildContext context) {
    final colors = AppColors.of(context);
    final theme = Theme.of(context).textTheme;
    final small = theme.bodySmall?.copyWith(color: colors.onSurfaceVariant);
    final width = table.columns.isNotEmpty
        ? table.columns.length
        : table.rows.fold(0, (w, r) => r.cells.length > w ? r.cells.length : w);
    return LayoutBuilder(
      builder: (context, constraints) {
        final natural = _columnWidths(context, width);
        // the floor grows with the text size, so large text never breaks a
        // word across lines; a table that cannot fit then scrolls instead
        final floor = MediaQuery.textScalerOf(context).scale(_minColumn);
        final widths = _fitted(natural, constraints.maxWidth, floor);
        final scrolls =
            widths.fold(0.0, (a, b) => a + b) > constraints.maxWidth + 0.5;
        return _table(context, width, widths, small, scrolls: scrolls);
      },
    );
  }

  /// [natural] shrunk to [available] when every column can keep at least
  /// [floor] (long cells then wrap); otherwise the natural widths, and the
  /// table scrolls sideways. A narrow column is never shrunk below its own
  /// natural width.
  static List<double> _fitted(
    List<double> natural,
    double available,
    double floor,
  ) {
    final total = natural.fold(0.0, (a, b) => a + b);
    if (!available.isFinite || total <= available) return natural;
    final floors = [for (final w in natural) w < floor ? w : floor];
    final floorTotal = floors.fold(0.0, (a, b) => a + b);
    if (floorTotal > available) return natural;
    final room = total - floorTotal;
    final cut = total - available;
    return [
      for (var i = 0; i < natural.length; i++)
        natural[i] - (natural[i] - floors[i]) * cut / room,
    ];
  }

  static const _minColumn = 96.0;

  Widget _table(
    BuildContext context,
    int width,
    List<double> widths,
    TextStyle? small, {
    required bool scrolls,
  }) {
    final rows = <Widget>[];
    var run = <StructureRow>[];
    void flush() {
      if (run.isEmpty) return;
      rows.add(_grid(context, run, widths));
      run = [];
    }

    for (final row in table.rows) {
      if (row.repeatedHeader != null) {
        flush();
        rows.add(
          Padding(
            padding: const EdgeInsets.symmetric(vertical: AppSpacing.xxs),
            child: Text(
              'PDF page ${row.pdfPage}, which repeats the column header: '
              '${row.repeatedHeader}',
              style: small?.copyWith(fontStyle: FontStyle.italic),
            ),
          ),
        );
      }
      if (row.kind == StructureRowKind.group) {
        flush();
        rows.add(
          Padding(
            padding: const EdgeInsets.symmetric(vertical: AppSpacing.xs),
            child: Text.rich(
              TextSpan(children: inlineSpans(row.cells.join(' '))),
              style: style?.copyWith(fontWeight: FontWeight.w600),
            ),
          ),
        );
      } else {
        run.add(row);
      }
    }
    flush();
    final body = Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        if (table.columns.isNotEmpty)
          _grid(context, const [], widths, header: table.columns),
        ...rows,
      ],
    );
    if (!scrolls) return body;
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        Padding(
          padding: const EdgeInsets.only(bottom: AppSpacing.xxs),
          child: Text(
            'This table is wider than the screen: swipe sideways to see all '
            'its columns.',
            style: small,
          ),
        ),
        SingleChildScrollView(scrollDirection: Axis.horizontal, child: body),
      ],
    );
  }

  /// The widest cell of each column across the whole table, so the runs
  /// between page breaks and captions keep their columns in line; a long cell
  /// wraps at [_maxColumn] instead of widening its column.
  List<double> _columnWidths(BuildContext context, int width) {
    final scaler = MediaQuery.textScalerOf(context);
    final cached = _measured[table];
    if (cached != null && cached.$1 == scaler && cached.$2 == style) {
      return cached.$3; // Appendix I alone has over a thousand cells to lay out
    }
    final bold = style?.copyWith(fontWeight: FontWeight.w600);
    final widths = List.filled(width, 0.0);
    void measure(List<String> cells, TextStyle? cellStyle) {
      for (var i = 0; i < width && i < cells.length; i++) {
        final painter = TextPainter(
          text: TextSpan(children: inlineSpans(cells[i]), style: cellStyle),
          textDirection: TextDirection.ltr,
          textScaler: scaler,
        )..layout();
        if (painter.maxIntrinsicWidth > widths[i]) {
          widths[i] = painter.maxIntrinsicWidth;
        }
        painter.dispose();
      }
    }

    measure(table.columns, bold);
    for (final row in table.rows) {
      if (row.kind != StructureRowKind.group) {
        measure(row.cells, row.kind == StructureRowKind.total ? bold : style);
      }
    }
    final result = [
      for (final w in widths)
        (w < _maxColumn ? w : _maxColumn) + 2 * AppSpacing.xs + 1,
    ];
    _measured[table] = (scaler, style, result);
    return result;
  }

  static const _maxColumn = 260.0;

  /// Column widths by table, for the text scale and style they were measured
  /// with, so a rebuild does not lay out every cell again.
  static final _measured = Expando<(TextScaler, TextStyle?, List<double>)>(
    'column widths',
  );

  Widget _grid(
    BuildContext context,
    List<StructureRow> rows,
    List<double> widths, {
    List<String>? header,
  }) {
    final colors = AppColors.of(context);
    final width = widths.length;
    TableRow line(List<String> cells, {bool bold = false}) => TableRow(
      children: [
        for (var i = 0; i < width; i++)
          Padding(
            padding: const EdgeInsets.symmetric(
              horizontal: AppSpacing.xs,
              vertical: AppSpacing.xxs,
            ),
            child: Text.rich(
              TextSpan(children: inlineSpans(i < cells.length ? cells[i] : '')),
              style: bold
                  ? style?.copyWith(fontWeight: FontWeight.w600)
                  : style,
            ),
          ),
      ],
    );
    return Table(
      columnWidths: {
        for (var i = 0; i < width; i++) i: FixedColumnWidth(widths[i]),
      },
      border: TableBorder(
        horizontalInside: BorderSide(color: colors.outline, width: 0.5),
        bottom: BorderSide(color: colors.outline, width: 0.5),
      ),
      children: [
        if (header != null) line(header, bold: true),
        for (final row in rows)
          line(row.cells, bold: row.kind == StructureRowKind.total),
      ],
    );
  }
}

const _raised = '⁰¹²³⁴⁵⁶⁷⁸⁹';
final _inline = RegExp(r'\[\^(\d+)\]|_([^_]+)_');

/// [text] with its note markers raised and its `_italic_` stretches set in
/// italics, as the official text view shows them.
List<InlineSpan> inlineSpans(String text) {
  final spans = <InlineSpan>[];
  var at = 0;
  for (final match in _inline.allMatches(text)) {
    if (match.start > at) {
      spans.add(TextSpan(text: text.substring(at, match.start)));
    }
    final note = match.group(1);
    if (note != null) {
      spans.add(
        TextSpan(
          text: [for (final d in note.codeUnits) _raised[d - 0x30]].join(),
          semanticsLabel: 'note $note',
        ),
      );
    } else {
      spans.add(
        TextSpan(
          text: match.group(2),
          style: const TextStyle(fontStyle: FontStyle.italic),
        ),
      );
    }
    at = match.end;
  }
  if (at < text.length) spans.add(TextSpan(text: text.substring(at)));
  return spans;
}

/// Says the edition leaves words out at a page break, with the official
/// publications that print them — never inside the official text.
class SourceGapNotice extends StatelessWidget {
  const SourceGapNotice({required this.gaps, super.key});

  final List<SourceGap> gaps;

  @override
  Widget build(BuildContext context) {
    if (gaps.isEmpty) return const SizedBox.shrink();
    final colors = AppColors.of(context);
    final theme = Theme.of(context).textTheme;
    final style = theme.bodySmall;
    return Column(
      children: [
        for (final gap in gaps)
          Container(
            margin: const EdgeInsets.only(top: AppSpacing.sm),
            padding: const EdgeInsets.all(AppSpacing.sm),
            decoration: BoxDecoration(
              border: Border.all(color: colors.outline),
              borderRadius: BorderRadius.circular(8),
            ),
            child: SelectionArea(
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Semantics(
                    header: true,
                    child: Text(
                      'Source defect: words missing in this edition',
                      style: theme.titleSmall,
                    ),
                  ),
                  const SizedBox(height: AppSpacing.xxs),
                  Text(gap.note, style: style),
                  const SizedBox(height: AppSpacing.xxs),
                  Text(
                    'Printed before the gap (PDF ${gap.pdfPages.first}): '
                    '“${gap.printedBefore}”',
                    style: style,
                  ),
                  Text(
                    'Printed after it (PDF ${gap.pdfPages.last}): '
                    '“${gap.printedAfter}”',
                    style: style,
                  ),
                  for (final witness in gap.witnesses)
                    Padding(
                      padding: const EdgeInsets.only(top: AppSpacing.xxs),
                      child: Text(
                        '${witness.publication}, ${witness.edition}, '
                        'PDF page ${witness.pdfPage}, prints here: '
                        '“${witness.text}”',
                        style: style,
                      ),
                    ),
                  if (gap.keptAsPrinted)
                    Padding(
                      padding: const EdgeInsets.only(top: AppSpacing.xxs),
                      child: Text(
                        'Kept as printed: the words above are not inserted '
                        'into the official text, which is shown exactly as '
                        'this edition prints it.',
                        style: style?.copyWith(fontStyle: FontStyle.italic),
                      ),
                    ),
                  if (gap.awaitingReview)
                    Padding(
                      padding: const EdgeInsets.only(top: AppSpacing.xxs),
                      child: Text(
                        'A proposed correction awaiting review. The official '
                        'text above is shown exactly as this edition prints it.',
                        style: style?.copyWith(fontStyle: FontStyle.italic),
                      ),
                    ),
                ],
              ),
            ),
          ),
      ],
    );
  }
}
