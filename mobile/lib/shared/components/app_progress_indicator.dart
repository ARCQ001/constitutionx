/// Progress indicators — REQ-DS-003: linear, circular, XP ring, video bar.
///
/// REQ-A11Y-004: a progress indicator carries a semantic label and its value,
/// so a screen reader announces "62 percent" rather than an unlabelled shape.
library;

import 'package:flutter/material.dart';

import '../../core/theme/app_colors.dart';
import '../../core/theme/app_spacing.dart';
import '../../core/theme/app_typography.dart';

/// A determinate bar. Used for lesson and video progress.
class AppLinearProgress extends StatelessWidget {
  const AppLinearProgress({
    required this.value,
    required this.semanticLabel,
    this.height = 6,
    super.key,
  });

  /// 0.0 to 1.0.
  final double value;
  final String semanticLabel;
  final double height;

  @override
  Widget build(BuildContext context) {
    final colors = AppColors.of(context);
    final clamped = value.clamp(0.0, 1.0);
    return Semantics(
      label: semanticLabel,
      value: '${(clamped * 100).round()}%',
      child: ClipRRect(
        borderRadius: BorderRadius.circular(AppRadius.pill),
        child: LinearProgressIndicator(
          value: clamped,
          minHeight: height,
          backgroundColor: colors.surfaceVariant,
          valueColor: AlwaysStoppedAnimation<Color>(colors.primary),
        ),
      ),
    );
  }
}

/// An indeterminate spinner, for blocking actions under a second only
/// (REQ-UIX-008 — content screens use a skeleton instead).
class AppCircularProgress extends StatelessWidget {
  const AppCircularProgress({
    this.semanticLabel = 'Loading',
    this.size = AppIconSize.lg,
    super.key,
  });

  final String semanticLabel;
  final double size;

  @override
  Widget build(BuildContext context) {
    final colors = AppColors.of(context);
    return Semantics(
      label: semanticLabel,
      child: SizedBox(
        height: size,
        width: size,
        child: CircularProgressIndicator(strokeWidth: 3, color: colors.primary),
      ),
    );
  }
}

/// The XP ring: a circular progress track with the level in the middle.
class AppXpRing extends StatelessWidget {
  const AppXpRing({
    required this.progress,
    required this.centerLabel,
    required this.semanticLabel,
    this.diameter = 72,
    super.key,
  });

  /// 0.0 to 1.0 toward the next level.
  final double progress;
  final String centerLabel;
  final String semanticLabel;
  final double diameter;

  @override
  Widget build(BuildContext context) {
    final colors = AppColors.of(context);
    final clamped = progress.clamp(0.0, 1.0);
    return Semantics(
      label: semanticLabel,
      value: '${(clamped * 100).round()}%',
      excludeSemantics: true,
      child: SizedBox(
        height: diameter,
        width: diameter,
        child: Stack(
          alignment: Alignment.center,
          children: [
            SizedBox(
              height: diameter,
              width: diameter,
              child: CircularProgressIndicator(
                value: clamped,
                strokeWidth: 6,
                backgroundColor: colors.surfaceVariant,
                valueColor: AlwaysStoppedAnimation<Color>(colors.primary),
              ),
            ),
            Text(
              centerLabel,
              style: AppTypography.labelLarge.copyWith(color: colors.onSurface),
            ),
          ],
        ),
      ),
    );
  }
}
