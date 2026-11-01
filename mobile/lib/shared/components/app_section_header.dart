/// Section header — REQ-DS-003: title plus an optional action.
library;

import 'package:flutter/material.dart';

import '../../core/theme/app_colors.dart';
import '../../core/theme/app_spacing.dart';
import '../../core/theme/app_typography.dart';
import 'app_button.dart';

class AppSectionHeader extends StatelessWidget {
  const AppSectionHeader({
    required this.title,
    this.subtitle,
    this.actionLabel,
    this.onAction,
    super.key,
  });

  final String title;
  final String? subtitle;
  final String? actionLabel;
  final VoidCallback? onAction;

  @override
  Widget build(BuildContext context) {
    final colors = AppColors.of(context);
    return Padding(
      padding: const EdgeInsets.fromLTRB(
        AppSpacing.md,
        AppSpacing.lg,
        AppSpacing.md,
        AppSpacing.xs,
      ),
      child: Row(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Expanded(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                // Marked as a heading so screen-reader users can move between
                // sections directly (REQ-A11Y-008).
                Semantics(
                  header: true,
                  child: Text(
                    title,
                    style: AppTypography.titleLarge.copyWith(
                      color: colors.onBackground,
                    ),
                  ),
                ),
                // A short saffron rule under the serif title, as an editorial
                // accent. Decorative only.
                const SizedBox(height: AppSpacing.xxs),
                ExcludeSemantics(
                  child: Container(
                    width: AppSpacing.lg,
                    height: 2,
                    color: colors.secondary,
                  ),
                ),
                if (subtitle != null) ...[
                  const SizedBox(height: AppSpacing.xxs),
                  Text(
                    subtitle!,
                    style: AppTypography.bodySmall.copyWith(
                      color: colors.onSurfaceVariant,
                    ),
                  ),
                ],
              ],
            ),
          ),
          if (actionLabel != null && onAction != null)
            AppButton(
              label: actionLabel!,
              onPressed: onAction,
              variant: AppButtonVariant.tertiary,
            ),
        ],
      ),
    );
  }
}
