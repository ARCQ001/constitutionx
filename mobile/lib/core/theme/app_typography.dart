/// Type scale tokens — REQ-DS-002, REQ-UIX-011.
///
/// REQ-UIX-011 is explicit: body text is at least 14 sp with a line height of
/// at least 1.4, and the measure must stay comfortable for long constitutional
/// explanations. Sizes here are logical pixels; Flutter scales them by the
/// user's text-scale setting, which REQ-A11Y-005 requires to work to 200%.
///
/// Feature code selects a role from this scale. It never sets a raw
/// `fontSize` (REQ-FE-012).
library;

import 'package:flutter/material.dart';

abstract final class AppTypography {
  /// The Samvidhan pair, bundled (assets/fonts): Playfair Display for display
  /// and headline roles, Plus Jakarta Sans for titles, body and labels.
  /// Devanagari falls back to the system's Noto faces at the same size.
  static const String serif = 'Playfair Display';
  static const String sans = 'Plus Jakarta Sans';

  /// Line heights are multipliers, per REQ-UIX-011's >= 1.4 floor for body.
  static const TextStyle displayLarge = TextStyle(
    fontFamily: serif,
    fontSize: 34,
    height: 1.24,
    fontWeight: FontWeight.w700,
    letterSpacing: -0.4,
  );

  static const TextStyle headlineLarge = TextStyle(
    fontFamily: serif,
    fontSize: 28,
    height: 1.29,
    fontWeight: FontWeight.w700,
    letterSpacing: -0.25,
  );

  static const TextStyle headlineMedium = TextStyle(
    fontFamily: serif,
    fontSize: 24,
    height: 1.33,
    fontWeight: FontWeight.w600,
  );

  static const TextStyle titleLarge = TextStyle(
    fontFamily: sans,
    fontSize: 19,
    height: 1.40,
    fontWeight: FontWeight.w600,
  );

  static const TextStyle titleMedium = TextStyle(
    fontFamily: sans,
    fontSize: 16,
    height: 1.41,
    fontWeight: FontWeight.w600,
  );

  /// The reading style for constitutional prose: generous leading, normal weight.
  static const TextStyle bodyLarge = TextStyle(
    fontFamily: sans,
    fontSize: 16,
    height: 1.55,
    fontWeight: FontWeight.w400,
  );

  static const TextStyle bodyMedium = TextStyle(
    fontFamily: sans,
    fontSize: 15,
    height: 1.50,
    fontWeight: FontWeight.w400,
  );

  /// The smallest permitted body size — REQ-UIX-011 floor.
  static const TextStyle bodySmall = TextStyle(
    fontFamily: sans,
    fontSize: 14,
    height: 1.43,
    fontWeight: FontWeight.w400,
  );

  static const TextStyle labelLarge = TextStyle(
    fontFamily: sans,
    fontSize: 15,
    height: 1.40,
    fontWeight: FontWeight.w600,
    letterSpacing: 0.1,
  );

  static const TextStyle labelMedium = TextStyle(
    fontFamily: sans,
    fontSize: 13,
    height: 1.40,
    fontWeight: FontWeight.w600,
    letterSpacing: 0.2,
  );

  /// Metadata and overlines. Not for sentences — REQ-UIX-011 keeps prose >= 14.
  static const TextStyle labelSmall = TextStyle(
    fontFamily: sans,
    fontSize: 12,
    height: 1.40,
    fontWeight: FontWeight.w600,
    letterSpacing: 0.4,
  );

  /// Small uppercase, letter-spaced section label ("CONTINUE LEARNING").
  /// Callers pass the text already in upper case; it is metadata, not prose.
  static const TextStyle overline = TextStyle(
    fontFamily: sans,
    fontSize: 12,
    height: 1.40,
    fontWeight: FontWeight.w700,
    letterSpacing: 1.6,
  );

  /// Assembles the Material text theme from the scale above.
  static TextTheme textTheme(Color onSurface) {
    final base = TextTheme(
      displayLarge: displayLarge,
      headlineLarge: headlineLarge,
      headlineMedium: headlineMedium,
      titleLarge: titleLarge,
      titleMedium: titleMedium,
      bodyLarge: bodyLarge,
      bodyMedium: bodyMedium,
      bodySmall: bodySmall,
      labelLarge: labelLarge,
      labelMedium: labelMedium,
      labelSmall: labelSmall,
    );
    return base.apply(bodyColor: onSurface, displayColor: onSurface);
  }
}
