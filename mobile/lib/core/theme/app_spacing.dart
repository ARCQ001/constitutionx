/// Spacing, radius, elevation and icon-size tokens — REQ-DS-002.
///
/// Feature code reads these; it never writes a raw number (REQ-FE-012).
library;

/// The spacing scale fixed by REQ-DS-002: 4, 8, 12, 16, 24, 32, 48.
abstract final class AppSpacing {
  static const double xxs = 4;
  static const double xs = 8;
  static const double sm = 12;
  static const double md = 16;
  static const double lg = 24;
  static const double xl = 32;
  static const double xxl = 48;
}

/// Corner radii.
abstract final class AppRadius {
  static const double sm = 8;
  static const double md = 12;

  /// Cards and reading surfaces (Samvidhan `rounded-2xl`).
  static const double lg = 16;

  /// Hero cards and large feature surfaces.
  static const double xl = 20;
  static const double pill = 999;
}

/// Elevation steps. Kept shallow: depth is used for meaning, not decoration.
abstract final class AppElevation {
  static const double none = 0;
  static const double raised = 1;
  static const double overlay = 3;
  static const double modal = 6;
}

/// Icon sizes.
abstract final class AppIconSize {
  static const double sm = 16;
  static const double md = 24;
  static const double lg = 32;

  /// Illustration-scale icon for empty and error states.
  static const double hero = 56;
}

/// The minimum interactive dimension — REQ-A11Y-003 (48x48 dp), with the
/// 8 dp separation the same requirement asks for.
abstract final class AppTouchTarget {
  static const double minimum = 48;
  static const double minimumSpacing = AppSpacing.xs;
}
