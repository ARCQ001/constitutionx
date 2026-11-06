/// List row — REQ-DS-003: leading, title, subtitle, trailing, tap feedback.
///
/// REQ-A11Y-005: at large text sizes a trailing widget such as a badge cannot
/// shrink, and beside the title it would push the row past the screen's edge.
/// From [stackTrailingAtTextScale] up it goes beneath the title instead, so
/// the row grows taller rather than overflowing.
library;

import 'package:flutter/material.dart';

import '../../core/theme/app_colors.dart';
import '../../core/theme/app_motion.dart';
import '../../core/theme/app_spacing.dart';
import '../../core/theme/app_typography.dart';

/// The text scale from which a row's trailing widget sits beneath its title.
const stackTrailingAtTextScale = 1.3;

class AppListTile extends StatelessWidget {
  const AppListTile({
    required this.title,
    this.subtitle,
    this.leading,
    this.trailing,
    this.onTap,
    this.semanticLabel,
    this.subtitleMaxLines,
    super.key,
  });

  final String title;
  final String? subtitle;
  final Widget? leading;
  final Widget? trailing;
  final VoidCallback? onTap;

  /// Overrides what a screen reader announces, so a row reads as one sentence
  /// rather than a stream of fragments (REQ-A11Y-008).
  final String? semanticLabel;

  /// Clamps a long subtitle in dense libraries; the full text stays on the detail screen.
  final int? subtitleMaxLines;

  @override
  Widget build(BuildContext context) {
    final colors = AppColors.of(context);
    final stacked =
        trailing != null &&
        MediaQuery.textScalerOf(context).scale(1) >= stackTrailingAtTextScale;
    return Semantics(
      button: onTap != null,
      label: semanticLabel,
      excludeSemantics: semanticLabel != null,
      // A label replaces the children, the InkWell's tap with them, so the tap
      // is given here. Without one the InkWell's tap stays, and must not be
      // doubled.
      onTap: semanticLabel != null ? onTap : null,
      child: Material(
        color: Colors.transparent,
        child: InkWell(
          onTap: onTap,
          splashColor: colors.primary.withValues(alpha: AppOpacity.pressed),
          highlightColor: colors.primary.withValues(alpha: AppOpacity.hover),
          child: Container(
            constraints: const BoxConstraints(
              minHeight: AppTouchTarget.minimum,
            ),
            padding: const EdgeInsets.symmetric(
              horizontal: AppSpacing.md,
              vertical: AppSpacing.sm,
            ),
            child: Row(
              children: [
                if (leading != null) ...[
                  // Leading glyphs take the accent colour unless the caller
                  // chose one, like the outlined icons of the reference look.
                  IconTheme.merge(
                    data: IconThemeData(
                      color: colors.primary,
                      size: AppIconSize.md,
                    ),
                    child: leading!,
                  ),
                  const SizedBox(width: AppSpacing.sm),
                ],
                Expanded(
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Text(
                        title,
                        style: AppTypography.titleMedium.copyWith(
                          color: colors.onSurface,
                        ),
                      ),
                      if (subtitle != null) ...[
                        const SizedBox(height: AppSpacing.xxs),
                        Text(
                          subtitle!,
                          maxLines: subtitleMaxLines,
                          overflow: subtitleMaxLines == null
                              ? null
                              : TextOverflow.ellipsis,
                          style: AppTypography.bodySmall.copyWith(
                            color: colors.onSurfaceVariant,
                          ),
                        ),
                      ],
                      if (stacked) ...[
                        const SizedBox(height: AppSpacing.xs),
                        trailing!,
                      ],
                    ],
                  ),
                ),
                if (trailing != null && !stacked) ...[
                  const SizedBox(width: AppSpacing.sm),
                  trailing!,
                ],
              ],
            ),
          ),
        ),
      ),
    );
  }
}
