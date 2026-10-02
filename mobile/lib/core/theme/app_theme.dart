/// Theme assembly — REQ-DS-001, REQ-DS-002, REQ-UIX-013, REQ-FE-012.
///
/// The single place `ThemeData` is built. Both modes exist from day one
/// (REQ-UIX-013), and every value comes from the token files beside this one:
/// no colour, size or radius is written literally in feature code.
library;

import 'package:flutter/material.dart';

import 'app_colors.dart';
import 'app_motion.dart';
import 'app_spacing.dart';
import 'app_typography.dart';

abstract final class AppTheme {
  static ThemeData light() => _build(AppColorScheme.light);

  static ThemeData dark() => _build(AppColorScheme.dark);

  static ThemeData _build(AppColorScheme scheme) {
    final colors = scheme.toMaterialScheme();
    return ThemeData(
      useMaterial3: true,
      colorScheme: colors,
      scaffoldBackgroundColor: scheme.background,
      textTheme: AppTypography.textTheme(scheme.onSurface),
      extensions: <ThemeExtension<dynamic>>[AppColors(scheme)],
      // REQ-PERF-001: InkRipple draws without a runtime shader. InkSparkle
      // compiled one on its first tap, which stalled a raster frame on device.
      splashFactory: InkRipple.splashFactory,
      // REQ-A11Y-003: every tap target is at least 48x48 dp.
      materialTapTargetSize: MaterialTapTargetSize.padded,
      visualDensity: VisualDensity.standard,
      appBarTheme: AppBarTheme(
        backgroundColor: scheme.background,
        foregroundColor: scheme.onBackground,
        elevation: AppElevation.none,
        scrolledUnderElevation: AppElevation.raised,
        centerTitle: false,
        titleTextStyle: AppTypography.titleLarge.copyWith(
          color: scheme.onBackground,
        ),
      ),
      dividerTheme: DividerThemeData(
        color: scheme.outline.withValues(alpha: AppOpacity.divider),
        space: AppSpacing.md,
        thickness: 1,
      ),
      pageTransitionsTheme: const PageTransitionsTheme(
        builders: <TargetPlatform, PageTransitionsBuilder>{
          TargetPlatform.android: FadeForwardsPageTransitionsBuilder(),
          TargetPlatform.iOS: CupertinoPageTransitionsBuilder(),
        },
      ),
    );
  }
}
