/// A reviewed lesson body, laid out for reading — ADR 0013 lessons, REQ-A11Y.
///
/// The body is plain text in blank-line separated blocks (written by the lesson
/// delivery tool after review): `## heading`, a paragraph, `• item` lines (one
/// list), `Sources: …`, `Amendment note: …` (kept visually apart from the
/// explanation) and `Note: …`. Nothing is reworded: each block is shown as
/// stored, and text without markers is simply paragraphs.
library;

import 'package:flutter/material.dart';

import '../../../core/theme/app_colors.dart';
import '../../../core/theme/app_spacing.dart';

class LessonBody extends StatelessWidget {
  const LessonBody({required this.body, super.key});

  final String body;

  @override
  Widget build(BuildContext context) {
    final colors = AppColors.of(context);
    final text = Theme.of(context).textTheme;
    final blocks = body
        .split(RegExp(r'\n\s*\n'))
        .map((b) => b.trim())
        .where((b) => b.isNotEmpty);
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        for (final block in blocks)
          Padding(
            padding: const EdgeInsets.only(bottom: AppSpacing.sm),
            child: _block(block, text, colors),
          ),
      ],
    );
  }

  Widget _block(String block, TextTheme text, AppColorScheme colors) {
    if (block.startsWith('## ')) {
      return Padding(
        padding: const EdgeInsets.only(top: AppSpacing.xs),
        child: Semantics(
          header: true,
          child: Text(block.substring(3), style: text.titleMedium),
        ),
      );
    }
    if (block.startsWith('• ')) {
      final items = block.split('\n').map((l) => l.replaceFirst('• ', ''));
      return Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          for (final item in items)
            Padding(
              padding: const EdgeInsets.only(bottom: AppSpacing.xxs),
              child: Row(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  ExcludeSemantics(child: Text('•  ', style: text.bodyLarge)),
                  Expanded(child: Text(item, style: text.bodyLarge)),
                ],
              ),
            ),
        ],
      );
    }
    if (block.startsWith('Sources: ')) {
      return Semantics(
        label: 'Sources',
        child: Text(
          block,
          style: text.bodySmall?.copyWith(color: colors.primary),
        ),
      );
    }
    if (block.startsWith('Amendment note: ')) {
      return Container(
        padding: const EdgeInsets.all(AppSpacing.sm),
        decoration: BoxDecoration(
          border: Border(left: BorderSide(color: colors.outline, width: 3)),
        ),
        child: Text(
          block,
          style: text.bodyMedium?.copyWith(color: colors.onSurfaceVariant),
        ),
      );
    }
    if (block.startsWith('Note: ')) {
      return Text(
        block,
        style: text.bodySmall?.copyWith(color: colors.onSurfaceVariant),
      );
    }
    return Text(block, style: text.bodyLarge);
  }
}
