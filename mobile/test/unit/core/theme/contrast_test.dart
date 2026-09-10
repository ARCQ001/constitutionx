// Contrast tests — REQ-A11Y-002.
//
// Section 29 calls accessibility "MANDATORY, MEASURABLE", and REQ-A11Y-002
// gives the numbers: 4.5:1 for normal text, 3:1 for large text and meaningful
// icons, in BOTH themes. These tests compute the real WCAG 2.x ratio for every
// foreground/background pair the design system uses, so a palette edit that
// breaks contrast fails CI instead of shipping.

import 'dart:math' as math;
import 'dart:ui';

import 'package:constitutionx/core/theme/app_colors.dart';
import 'package:flutter_test/flutter_test.dart';

/// Relative luminance, per the WCAG definition.
double _relativeLuminance(Color color) {
  double channel(double component) {
    return component <= 0.04045
        ? component / 12.92
        : math.pow((component + 0.055) / 1.055, 2.4).toDouble();
  }

  return 0.2126 * channel(color.r) +
      0.7152 * channel(color.g) +
      0.0722 * channel(color.b);
}

/// WCAG contrast ratio between two opaque colours, from 1.0 to 21.0.
double contrastRatio(Color a, Color b) {
  final la = _relativeLuminance(a);
  final lb = _relativeLuminance(b);
  final lighter = math.max(la, lb);
  final darker = math.min(la, lb);
  return (lighter + 0.05) / (darker + 0.05);
}

typedef _Pair = (String name, Color foreground, Color background);

/// Pairs carrying normal-size text — 4.5:1 floor.
List<_Pair> _textPairs(AppColorScheme s) => [
  ('onPrimary on primary', s.onPrimary, s.primary),
  (
    'onPrimaryContainer on primaryContainer',
    s.onPrimaryContainer,
    s.primaryContainer,
  ),
  ('onSecondary on secondary', s.onSecondary, s.secondary),
  ('onBackground on background', s.onBackground, s.background),
  ('onSurface on surface', s.onSurface, s.surface),
  ('onSurfaceVariant on surfaceVariant', s.onSurfaceVariant, s.surfaceVariant),
  ('onSurfaceVariant on surface', s.onSurfaceVariant, s.surface),
  ('onError on error', s.onError, s.error),
  ('onSuccess on success', s.onSuccess, s.success),
  ('onWarning on warning', s.onWarning, s.warning),
  ('onInfo on info', s.onInfo, s.info),
];

/// Pairs carrying meaningful non-text marks — 3:1 floor.
List<_Pair> _nonTextPairs(AppColorScheme s) => [
  ('outline on surface', s.outline, s.surface),
  ('outline on background', s.outline, s.background),
  ('primary on surface', s.primary, s.surface),
  ('error on surface', s.error, s.surface),
  ('success on surface', s.success, s.surface),
  ('warning on surface', s.warning, s.surface),
  ('info on surface', s.info, s.surface),
];

void main() {
  group('the contrast helper matches known WCAG values', () {
    test('black on white is 21:1', () {
      expect(
        contrastRatio(const Color(0xFF000000), const Color(0xFFFFFFFF)),
        closeTo(21, 0.01),
      );
    });

    test('a colour against itself is 1:1', () {
      expect(
        contrastRatio(const Color(0xFF767676), const Color(0xFF767676)),
        closeTo(1, 0.001),
      );
    });

    test('mid grey on white is the documented 4.54:1', () {
      expect(
        contrastRatio(const Color(0xFF767676), const Color(0xFFFFFFFF)),
        closeTo(4.54, 0.02),
      );
    });
  });

  for (final (mode, scheme) in [
    ('light', AppColorScheme.light),
    ('dark', AppColorScheme.dark),
  ]) {
    group('$mode theme meets REQ-A11Y-002', () {
      for (final (name, foreground, background) in _textPairs(scheme)) {
        test('$name reaches 4.5:1 for normal text', () {
          expect(
            contrastRatio(foreground, background),
            greaterThanOrEqualTo(4.5),
            reason: '$name fails the normal-text contrast floor in $mode mode',
          );
        });
      }

      for (final (name, foreground, background) in _nonTextPairs(scheme)) {
        test('$name reaches 3:1 for meaningful non-text', () {
          expect(
            contrastRatio(foreground, background),
            greaterThanOrEqualTo(3.0),
            reason: '$name fails the non-text contrast floor in $mode mode',
          );
        });
      }
    });
  }
}
