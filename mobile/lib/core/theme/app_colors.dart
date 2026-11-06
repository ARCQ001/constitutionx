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
    required this.heroAccent,
    required this.hairline,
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
  /// screen, with its foreground. [heroAccent] reads on it at > 4.5:1.
  final Color hero;
  final Color onHero;

  /// The accent that reads on [hero] (saffron tint, > 4.5:1 on navy).
  final Color heroAccent;

  /// The warm parchment hairline around cards (decoration, not meaning).
  final Color hairline;
  final Brightness brightness;

  /// Light mode — the Samvidhan parchment page, white reading cards, Ashoka
  /// navy for headings and main actions, and saffron ink for accents.
  static const AppColorScheme light = AppColorScheme(
    primary: Color(0xFF0E1C2F),
    onPrimary: Color(0xFFFFFFFF),
    primaryContainer: Color(0xFFD6E3FE),
    onPrimaryContainer: Color(0xFF0E1C2F),
    secondary: Color(0xFFA23F00),
    onSecondary: Color(0xFFFFFFFF),
    background: Color(0xFFFBF9F5),
    onBackground: Color(0xFF1B1C1A),
    surface: Color(0xFFFFFFFF),
    onSurface: Color(0xFF1B1C1A),
    surfaceVariant: Color(0xFFF5F0E6),
    onSurfaceVariant: Color(0xFF44474C),
    outline: Color(0xFF75777D),
    error: Color(0xFFBA1A1A),
    onError: Color(0xFFFFFFFF),
    success: Color(0xFF15803D),
    onSuccess: Color(0xFFFFFFFF),
    warning: Color(0xFF7C2E00),
    onWarning: Color(0xFFFFFFFF),
    info: Color(0xFF3A475C),
    onInfo: Color(0xFFFFFFFF),
    hero: Color(0xFF0E1C2F),
    onHero: Color(0xFFFFFFFF),
    heroAccent: Color(0xFFFFB595),
    hairline: Color(0xFFE2D9C8),
    brightness: Brightness.light,
  );

  /// Dark mode — Ashoka navy surfaces, warm ivory text and the saffron tint.
  static const AppColorScheme dark = AppColorScheme(
    primary: Color(0xFFBAC7E1),
    onPrimary: Color(0xFF0E1C2F),
    primaryContainer: Color(0xFF2A3A52),
    onPrimaryContainer: Color(0xFFD6E3FE),
    secondary: Color(0xFFFFB595),
    onSecondary: Color(0xFF581F00),
    background: Color(0xFF0B121D),
    onBackground: Color(0xFFEFEDE8),
    surface: Color(0xFF141D2B),
    onSurface: Color(0xFFEFEDE8),
    surfaceVariant: Color(0xFF1E2838),
    onSurfaceVariant: Color(0xFFC5C6CD),
    outline: Color(0xFF8F9099),
    error: Color(0xFFFFB4AB),
    onError: Color(0xFF690005),
    success: Color(0xFF79DB8D),
    onSuccess: Color(0xFF00391A),
    warning: Color(0xFFFFB595),
    onWarning: Color(0xFF581F00),
    info: Color(0xFFBAC7E1),
    onInfo: Color(0xFF0E1C2F),
    hero: Color(0xFF1E3E62),
    onHero: Color(0xFFFFFFFF),
    heroAccent: Color(0xFFFFB595),
    hairline: Color(0xFF2E3A4D),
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
