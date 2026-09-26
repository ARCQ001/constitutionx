/// Citation list — REQ-DS-003, REQ-CIT-004.
///
/// Renders the sources behind a claim as chips showing document, Article and
/// version. REQ-CIT-004 is absolute: an AI answer without visible sources MUST
/// NOT render, so this component exists before anything that produces an AI
/// answer, and every such surface composes it.
///
/// REQ-UIX-002: identifiers are never shown. [Citation] carries `citationId`,
/// `chunkId` and `sourceId` for correlation, and none of them reach the screen.
///
/// The Citation model is section 16.1; the AI Teacher that fills it is Phase 12.
library;

import 'package:flutter/material.dart';

import '../../core/theme/app_colors.dart';
import '../../core/theme/app_spacing.dart';
import '../../core/theme/app_typography.dart';
import '../models/citation.dart';
import 'app_chip.dart';

class AppCitationList extends StatelessWidget {
  const AppCitationList({
    required this.citations,
    this.title = 'Sources',
    this.onCitationTap,
    super.key,
  });

  final List<Citation> citations;
  final String title;

  /// Opens the cited source. Phase 12 wires this to the Article or the video
  /// timestamp the citation points at.
  final void Function(Citation citation)? onCitationTap;

  @override
  Widget build(BuildContext context) {
    final colors = AppColors.of(context);

    // Rendering nothing is correct here: a caller with no citations must not
    // be showing an AI answer at all (REQ-CIT-004). Failing loudly is the
    // caller's job, not this component's.
    if (citations.isEmpty) return const SizedBox.shrink();

    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        Semantics(
          header: true,
          child: Text(
            title,
            style: AppTypography.labelMedium.copyWith(
              color: colors.onSurfaceVariant,
            ),
          ),
        ),
        const SizedBox(height: AppSpacing.xs),
        Wrap(
          spacing: AppSpacing.xs,
          runSpacing: AppSpacing.xs,
          children: [
            for (final citation in citations)
              AppChip(
                label: _label(citation),
                icon: citation.isFromMedia
                    ? Icons.play_circle_outline
                    : Icons.menu_book_outlined,
                tone: AppChipTone.primary,
                onTap: onCitationTap == null
                    ? null
                    : () => onCitationTap!(citation),
              ),
          ],
        ),
      ],
    );
  }

  /// Builds the visible label: the Article when there is one, else the
  /// document, always with the version so a reader can tell which text was
  /// cited (section 12 — provenance is part of the claim).
  static String _label(Citation citation) {
    final subject = citation.article != null
        ? 'Article ${citation.article}'
        : citation.document;
    final moment = citation.isFromMedia && citation.startSeconds != null
        ? ' · ${_timestamp(citation.startSeconds!)}'
        : '';
    return '$subject · v${citation.version}$moment';
  }

  /// Formats a transcript offset as m:ss, so a video citation points at the
  /// moment the claim was made (REQ-VID-019).
  static String _timestamp(double seconds) {
    final total = seconds.round();
    final minutes = total ~/ 60;
    final remainder = (total % 60).toString().padLeft(2, '0');
    return '$minutes:$remainder';
  }
}
