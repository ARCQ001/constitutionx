/// An Article's official text, as printed — REQ-CNT-010, REQ-A11Y-003,
/// REQ-A11Y-004; ADR 0012 (A3, mobile contract).
///
/// Every printed paragraph is a paragraph here, with its italic runs in
/// italics. A note marker shows as a raised number that screen readers
/// announce as "note n"; it is not a tap target, so there are no controls
/// under 48 dp. The notes follow a rule, each opened by its number, in the
/// order printed. No character is added, dropped or corrected: the only
/// changes are the form's own markup (`_`, `[^n]`, `---`, `[^n]: `) becoming
/// typography. An omitted Article shows its omission note and nothing else.
///
/// Text that is not in the REQ-CNT-010 form is shown verbatim, as one block,
/// rather than half-formatted or not at all — every served character stays
/// readable. The server refuses such text, so only a defect can send it.
library;

import 'package:flutter/material.dart';

import '../../../core/theme/app_colors.dart';
import '../../../core/theme/app_spacing.dart';
import '../domain/official_text.dart';

class OfficialTextView extends StatelessWidget {
  const OfficialTextView({required this.text, super.key});

  /// `official_text` exactly as served.
  final String text;

  @override
  Widget build(BuildContext context) {
    final OfficialText parsed;
    try {
      parsed = OfficialText.parse(text);
    } on FormatException {
      return Text(text, style: Theme.of(context).textTheme.bodyLarge);
    }
    final colors = AppColors.of(context);
    final textTheme = Theme.of(context).textTheme;
    final noteStyle = textTheme.bodySmall?.copyWith(
      color: colors.onSurfaceVariant,
    );
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        for (final runs in parsed.paragraphs)
          Padding(
            padding: const EdgeInsets.only(bottom: AppSpacing.sm),
            child: Text.rich(
              TextSpan(children: [for (final run in runs) _span(run)]),
              style: textTheme.bodyLarge,
            ),
          ),
        if (parsed.notes.isNotEmpty) ...[
          Divider(color: colors.outline, height: AppSpacing.lg),
          for (final note in parsed.notes)
            Padding(
              padding: const EdgeInsets.only(bottom: AppSpacing.xs),
              child: Text.rich(
                TextSpan(
                  children: [
                    _marker(note.number),
                    const TextSpan(text: ' '),
                    for (final run in note.runs) _span(run),
                  ],
                ),
                style: noteStyle,
              ),
            ),
        ],
      ],
    );
  }

  static InlineSpan _span(OfficialRun run) => switch (run) {
    OfficialWords(:final text, :final italic) => TextSpan(
      text: text,
      style: italic ? const TextStyle(fontStyle: FontStyle.italic) : null,
    ),
    OfficialNoteMarker(:final number) => _marker(number),
  };

  /// A raised number, read as "note n". No recognizer: never a tap target.
  static TextSpan _marker(int number) =>
      TextSpan(text: superscript(number), semanticsLabel: 'note $number');

  static const _raised = '⁰¹²³⁴⁵⁶⁷⁸⁹';

  /// [number] in superscript digits, which need no font feature to look
  /// raised.
  @visibleForTesting
  static String superscript(int number) =>
      [for (final digit in '$number'.codeUnits) _raised[digit - 0x30]].join();
}
