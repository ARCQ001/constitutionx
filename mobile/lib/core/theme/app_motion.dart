/// Motion tokens — REQ-DS-002, REQ-UIX-006, REQ-UIX-007, REQ-A11Y-007.
///
/// REQ-UIX-007 fixes transitions at 150-300 ms with standard easing. Anything
/// outside that range is decoration, and decoration is not a reason to delay
/// content.
library;

import 'package:flutter/widgets.dart';

abstract final class AppDuration {
  /// Immediate tap acknowledgement — REQ-UIX-006 requires feedback under 100 ms.
  static const Duration feedback = Duration(milliseconds: 90);
  static const Duration short = Duration(milliseconds: 150);
  static const Duration medium = Duration(milliseconds: 220);
  static const Duration long = Duration(milliseconds: 300);

  /// How long a skeleton shimmer takes to cross its shape.
  static const Duration shimmer = Duration(milliseconds: 1200);
}

abstract final class AppCurves {
  static const Curve standard = Curves.easeInOutCubic;
  static const Curve entering = Curves.easeOutCubic;
  static const Curve exiting = Curves.easeInCubic;
}

/// Opacity states — REQ-DS-002.
abstract final class AppOpacity {
  static const double hover = 0.08;
  static const double pressed = 0.12;
  static const double disabled = 0.38;
  static const double muted = 0.60;

  /// Subtle separators and chip outlines.
  static const double border = 0.40;
  static const double divider = 0.24;
}

/// Resolves motion against the platform's reduced-motion setting.
///
/// REQ-A11Y-007: animations respect reduced motion, and no essential
/// information is carried by motion alone. Callers ask for a duration and get
/// [Duration.zero] when the user has asked the system to stop animating.
Duration resolveDuration(BuildContext context, Duration preferred) {
  return MediaQuery.disableAnimationsOf(context) ? Duration.zero : preferred;
}
