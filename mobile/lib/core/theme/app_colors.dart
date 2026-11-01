/// Colour role tokens — REQ-DS-002, REQ-A11Y-002, REQ-A11Y-006.
///
/// Every role carries its own `on*` pair so foreground colour is never guessed
/// at the call site. Both themes are defined here; REQ-UIX-013 requires the
/// system to be mode-aware from day one.
///
/// Contrast is a requirement, not an aesthetic: REQ-A11Y-002 sets 4.5:1 for
/// normal text and 3:1 for large text and meaningful icons, in **both** themes.
/// `test/unit/core/theme/contrast_test.dart` computes the real WCAG ratio for
/// every pair below, so a palette change that breaks contrast fails CI.
///
/// REQ-A11Y-006: colour never carries meaning alone. `success`/`warning`/
/// `error` always accompany an icon or text label in the components.
library;

import 'package:flutter/material.dart';

/// The full set of colour roles for one theme mode.
@immutable
class AppColorScheme {
  const AppColorScheme({
    required this.primary,
    required this.onPrimary,
    required this.primaryContainer,
    required this.onPrimaryContainer,
    required this.secondary,
    required this.onSecondary,
    required this.background,
    required this.onBackground,
    required this.surface,
    required this.onSurface,
    required this.surfaceVariant,
    required this.onSurfaceVariant,
    required this.outline,
    required this.error,
    required this.onError,
    required this.success,
    required this.onSuccess,
    required this.warning,
    required this.onWarning,
    required this.info,
    required this.onInfo,
    required this.hero,
    required this.onHero,
    required this.brightness,
  });

  final Color primary;
  final Color onPrimary;
  final Color primaryContainer;
  final Color onPrimaryContainer;
  final Color secondary;
  final Color onSecondary;
  final Color background;
  final Color onBackground;
  final Color surface;
  final Color onSurface;
  final Color surfaceVariant;
  final Color onSurfaceVariant;
  final Color outline;
  final Color error;
  final Color onError;
  final Color success;
  final Color onSuccess;
  final Color warning;
  final Color onWarning;
  final Color info;
  final Color onInfo;

  /// The navy "hero" surface used for the one main continue action on a
  /// screen, with its foreground. The gold [secondary] reads on it at > 5:1.
  final Color hero;
  final Color onHero;
  final Brightness brightness;

  /// Light mode — warm cream page, ivory cards, deep navy primary and a
  /// muted gold accent (`secondary`) for the main call to action.
  static const AppColorScheme light = AppColorScheme(
    primary: Color(0xFF13264A),
    onPrimary: Color(0xFFFFFFFF),
    primaryContainer: Color(0xFFE4E8F1),
    onPrimaryContainer: Color(0xFF0E1C38),
    secondary: Color(0xFFC9A55A),
    onSecondary: Color(0xFF13264A),
    background: Color(0xFFF8F4EC),
    onBackground: Color(0xFF1A1F2B),
    surface: Color(0xFFFFFCF6),
    onSurface: Color(0xFF1A1F2B),
    surfaceVariant: Color(0xFFF1EADC),
    onSurfaceVariant: Color(0xFF4A4E58),
    outline: Color(0xFF7A7466),
    error: Color(0xFFA4131B),
    onError: Color(0xFFFFFFFF),
    success: Color(0xFF0F5C39),
    onSuccess: Color(0xFFFFFFFF),
    warning: Color(0xFF7A4A00),
    onWarning: Color(0xFFFFFFFF),
    info: Color(0xFF0B4F7A),
    onInfo: Color(0xFFFFFFFF),
    hero: Color(0xFF13264A),
    onHero: Color(0xFFFFFFFF),
    brightness: Brightness.light,
  );

  /// Dark mode — deep navy surfaces, cream text and the gold accent.
  static const AppColorScheme dark = AppColorScheme(
    primary: Color(0xFFE0C384),
    onPrimary: Color(0xFF13264A),
    primaryContainer: Color(0xFF24375E),
    onPrimaryContainer: Color(0xFFF1E6CC),
    secondary: Color(0xFFC9A55A),
    onSecondary: Color(0xFF13264A),
    background: Color(0xFF0B1426),
    onBackground: Color(0xFFF3EDE0),
    surface: Color(0xFF15233F),
    onSurface: Color(0xFFF3EDE0),
    surfaceVariant: Color(0xFF1F3052),
    onSurfaceVariant: Color(0xFFD2CAB8),
    outline: Color(0xFF8E95A6),
    error: Color(0xFFFFB4AA),
    onError: Color(0xFF551009),
    success: Color(0xFF7ED9A9),
    onSuccess: Color(0xFF00391F),
    warning: Color(0xFFF2C078),
    onWarning: Color(0xFF422C00),
    info: Color(0xFF97CDF0),
    onInfo: Color(0xFF00344F),
    hero: Color(0xFF24375E),
    onHero: Color(0xFFF3EDE0),
    brightness: Brightness.dark,
  );

  /// Bridges these roles onto the Material scheme the framework needs.
  ColorScheme toMaterialScheme() => ColorScheme(
    brightness: brightness,
    primary: primary,
    onPrimary: onPrimary,
    primaryContainer: primaryContainer,
    onPrimaryContainer: onPrimaryContainer,
    secondary: secondary,
    onSecondary: onSecondary,
    surface: surface,
    onSurface: onSurface,
    surfaceContainerHighest: surfaceVariant,
    onSurfaceVariant: onSurfaceVariant,
    outline: outline,
    error: error,
    onError: onError,
  );
}

/// Exposes [AppColorScheme] to widgets without threading it through builders.
///
/// Registered as a [ThemeExtension] so it follows the ambient theme mode
/// automatically and stays available to any descendant.
@immutable
class AppColors extends ThemeExtension<AppColors> {
  const AppColors(this.scheme);

  final AppColorScheme scheme;

  /// The roles for the current theme mode.
  ///
  /// Falls back to the scheme matching the ambient brightness when the
  /// extension is absent — for instance inside a surface that installs its own
  /// `ThemeData`. Rendering in the right mode with verified colours beats
  /// crashing the screen over a missing extension.
  static AppColorScheme of(BuildContext context) {
    final theme = Theme.of(context);
    final registered = theme.extension<AppColors>();
    if (registered != null) return registered.scheme;
    return theme.brightness == Brightness.dark
        ? AppColorScheme.dark
        : AppColorScheme.light;
  }

  @override
  AppColors copyWith({AppColorScheme? scheme}) =>
      AppColors(scheme ?? this.scheme);

  /// Colour roles switch at the mode boundary rather than interpolating: a
  /// half-blended role would sit at an unverified contrast ratio.
  @override
  AppColors lerp(covariant AppColors? other, double t) =>
      t < 0.5 ? this : (other ?? this);
}
