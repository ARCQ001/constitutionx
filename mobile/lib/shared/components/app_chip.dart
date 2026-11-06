/// Chips — REQ-DS-003: filter, topic, difficulty and status.
library;

import 'package:flutter/material.dart';

import '../../core/theme/app_colors.dart';
import '../../core/theme/app_motion.dart';
import '../../core/theme/app_spacing.dart';
import '../../core/theme/app_typography.dart';

enum AppChipTone { neutral, primary, success, warning, danger, info }

class AppChip extends StatelessWidget {
  const AppChip({
    required this.label,
    this.icon,
    this.tone = AppChipTone.neutral,
    this.selected = false,
    this.onTap,
    super.key,
  });

  final String label;

  /// REQ-A11Y-006: a chip that carries status must not rely on colour alone,
  /// so a toned chip pairs its colour with an icon and a readable label.
  final IconData? icon;
  final AppChipTone tone;
  final bool selected;
  final VoidCallback? onTap;

  @override
  Widget build(BuildContext context) {
    final colors = AppColors.of(context);
    // A selected chip is a filled navy pill (pale navy in dark mode), as in a
    // segmented control; the semantic selected flag carries the state too.
    final (foreground, background) = selected
        ? (colors.onPrimary, colors.primary)
        : _palette(colors);

    final chip = Container(
      constraints: onTap == null
          ? null
          : const BoxConstraints(minHeight: AppTouchTarget.minimum),
      padding: const EdgeInsets.symmetric(
        horizontal: AppSpacing.md,
        vertical: AppSpacing.xs,
      ),
      decoration: BoxDecoration(
        color: background,
        borderRadius: BorderRadius.circular(AppRadius.pill),
        border: Border.all(
          color: selected
              ? background
              : colors.outline.withValues(alpha: AppOpacity.border),
        ),
      ),
      child: Row(
        mainAxisSize: MainAxisSize.min,
        children: [
          if (selected && icon == null) ...[
            Icon(Icons.check, size: AppIconSize.sm, color: foreground),
            const SizedBox(width: AppSpacing.xxs),
          ],
          if (icon != null) ...[
            Icon(icon, size: AppIconSize.sm, color: foreground),
            const SizedBox(width: AppSpacing.xxs),
          ],
          Flexible(
            child: Text(
              label,
              style: AppTypography.labelMedium.copyWith(color: foreground),
            ),
          ),
        ],
      ),
    );

    if (onTap == null) return Semantics(label: label, child: chip);
    return Semantics(
      button: true,
      selected: selected,
      label: label,
      excludeSemantics: true,
      // excludeSemantics drops the InkWell's tap, so it is given here.
      onTap: onTap,
      child: InkWell(
        onTap: onTap,
        borderRadius: BorderRadius.circular(AppRadius.pill),
        child: chip,
      ),
    );
  }

  (Color, Color) _palette(AppColorScheme colors) => switch (tone) {
    AppChipTone.neutral => (colors.onSurfaceVariant, colors.surfaceVariant),
    AppChipTone.primary => (colors.onPrimaryContainer, colors.primaryContainer),
    AppChipTone.success => (colors.onSuccess, colors.success),
    AppChipTone.warning => (colors.onWarning, colors.warning),
    AppChipTone.danger => (colors.onError, colors.error),
    AppChipTone.info => (colors.onInfo, colors.info),
  };
}
