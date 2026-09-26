/// Content card — REQ-DS-003. Elevation and radius from tokens (REQ-FE-012).
library;

import 'package:flutter/material.dart';

import '../../core/theme/app_colors.dart';
import '../../core/theme/app_motion.dart';
import '../../core/theme/app_spacing.dart';

class AppCard extends StatelessWidget {
  const AppCard({
    required this.child,
    this.onTap,
    this.padding = const EdgeInsets.all(AppSpacing.md),
    this.semanticLabel,
    super.key,
  });

  final Widget child;
  final VoidCallback? onTap;
  final EdgeInsetsGeometry padding;
  final String? semanticLabel;

  @override
  Widget build(BuildContext context) {
    final colors = AppColors.of(context);
    final content = Padding(padding: padding, child: child);

    return Semantics(
      container: true,
      label: semanticLabel,
      button: onTap != null,
      child: Material(
        color: colors.surface,
        elevation: AppElevation.raised,
        shadowColor: colors.onSurface.withValues(alpha: AppOpacity.hover),
        borderRadius: BorderRadius.circular(AppRadius.lg),
        clipBehavior: Clip.antiAlias,
        child: onTap == null
            ? content
            : InkWell(
                onTap: onTap,
                splashColor: colors.primary.withValues(
                  alpha: AppOpacity.pressed,
                ),
                highlightColor: colors.primary.withValues(
                  alpha: AppOpacity.hover,
                ),
                child: content,
              ),
      ),
    );
  }
}
