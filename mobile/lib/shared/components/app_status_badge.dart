/// Legal-status badge — REQ-DS-003, REQ-A11Y-006.
///
/// Shows an assessed status (permitted, prohibited, conditional, or not
/// determined) as a pill with an icon AND the status in words. Colour is a
/// third cue, never the only one. The wording comes from the caller (the
/// domain's own label) and is shown unchanged.
library;

import 'package:flutter/material.dart';

import '../../core/theme/app_colors.dart';
import '../../core/theme/app_spacing.dart';
import '../../core/theme/app_typography.dart';

enum AppStatusKind { permitted, prohibited, conditional, unknown, info }

class AppStatusBadge extends StatelessWidget {
  const AppStatusBadge({required this.label, required this.kind, super.key});

  /// The status in words, e.g. "Permitted". Shown and announced as given.
  final String label;
  final AppStatusKind kind;

  /// Tint strength for the badge fill: light enough that the status colour
  /// keeps its text contrast on top of it.
  static const double _tint = 0.10;

  @override
  Widget build(BuildContext context) {
    final colors = AppColors.of(context);
    final (icon, accent) = switch (kind) {
      AppStatusKind.permitted => (Icons.check_circle_outline, colors.success),
      AppStatusKind.prohibited => (Icons.block, colors.error),
      AppStatusKind.conditional => (Icons.rule, colors.warning),
      AppStatusKind.unknown => (Icons.help_outline, colors.onSurfaceVariant),
      AppStatusKind.info => (Icons.info_outline, colors.info),
    };
    final fill = Color.alphaBlend(
      accent.withValues(alpha: _tint),
      colors.surface,
    );

    return Semantics(
      label: label,
      excludeSemantics: true,
      child: Container(
        padding: const EdgeInsets.symmetric(
          horizontal: AppSpacing.sm,
          vertical: AppSpacing.xxs,
        ),
        decoration: BoxDecoration(
          color: fill,
          borderRadius: BorderRadius.circular(AppRadius.pill),
          border: Border.all(color: accent),
        ),
        child: Row(
          mainAxisSize: MainAxisSize.min,
          children: [
            Icon(icon, size: AppIconSize.sm, color: accent),
            const SizedBox(width: AppSpacing.xxs),
            // REQ-A11Y-005: wraps at large text instead of overflowing.
            Flexible(
              child: Text(
                label,
                style: AppTypography.labelMedium.copyWith(color: accent),
              ),
            ),
          ],
        ),
      ),
    );
  }
}
