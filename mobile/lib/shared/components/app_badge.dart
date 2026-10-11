/// Badges — REQ-DS-003: streak, completed, new, verified-source.
///
/// REQ-A11Y-006: every badge carries an icon and a word, never colour alone.
library;

import 'package:flutter/material.dart';

import '../../core/theme/app_colors.dart';
import '../../core/theme/app_spacing.dart';
import '../../core/theme/app_typography.dart';

enum AppBadgeKind { verifiedSource, completed, isNew, streak }

class AppBadge extends StatelessWidget {
  const AppBadge({required this.kind, this.label, super.key});

  final AppBadgeKind kind;

  /// Overrides the default wording, e.g. a streak count.
  final String? label;

  @override
  Widget build(BuildContext context) {
    final colors = AppColors.of(context);
    final (icon, text, foreground, background) = switch (kind) {
      AppBadgeKind.verifiedSource => (
        Icons.verified_outlined,
        label ?? 'Verified source',
        colors.onSuccess,
        colors.success,
      ),
      AppBadgeKind.completed => (
        Icons.check_circle_outline,
        label ?? 'Completed',
        colors.onSuccess,
        colors.success,
      ),
      AppBadgeKind.isNew => (
        Icons.fiber_new_outlined,
        label ?? 'New',
        colors.onInfo,
        colors.info,
      ),
      AppBadgeKind.streak => (
        Icons.local_fire_department_outlined,
        label ?? 'Streak',
        colors.onWarning,
        colors.warning,
      ),
    };

    return Semantics(
      label: text,
      excludeSemantics: true,
      child: Container(
        padding: const EdgeInsets.symmetric(
          horizontal: AppSpacing.xs,
          vertical: AppSpacing.xxs,
        ),
        decoration: BoxDecoration(
          color: background,
          borderRadius: BorderRadius.circular(AppRadius.sm),
        ),
        child: Row(
          mainAxisSize: MainAxisSize.min,
          children: [
            Icon(icon, size: AppIconSize.sm, color: foreground),
            const SizedBox(width: AppSpacing.xxs),
            // REQ-A11Y-005: at large text sizes the label wraps within the
            // space it is given, instead of pushing past the screen's edge.
            Flexible(
              child: Text(
                text,
                style: AppTypography.labelSmall.copyWith(color: foreground),
              ),
            ),
          ],
        ),
      ),
    );
  }
}
