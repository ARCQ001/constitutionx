// Contrast tests — REQ-A11Y-002.
//
// Section 29 calls accessibility "MANDATORY, MEASURABLE", and REQ-A11Y-002
// gives the numbers: 4.5:1 for normal text, 3:1 for large text and meaningful
// icons, in BOTH themes. These tests compute the real WCAG 2.x ratio for every
// foreground/background pair the design system uses, so a palette edit that
// breaks contrast fails CI instead of shipping.

import 'dart:math' as math;

import 'package:constitutionx/core/theme/app_colors.dart';
import 'package:constitutionx/core/theme/app_motion.dart';
import 'package:constitutionx/core/theme/app_theme.dart';
import 'package:constitutionx/shared/components/app_button.dart';
import 'package:flutter/material.dart';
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
  // Saffron ink is used for labels on cards and the page.
  ('secondary on surface', s.secondary, s.surface),
  ('secondary on background', s.secondary, s.background),
  ('warning on surface', s.warning, s.surface),
  ('onHero on hero', s.onHero, s.hero),
  ('heroAccent on hero', s.heroAccent, s.hero),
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

  // Token pairs alone missed a real defect: AppButton dimmed its whole layer
  // while loading, so the spinner reached only ~2:1 against its own fill on
  // the device. These tests measure the rendered component instead — the
  // opacity actually applied, and the colours actually painted — composited
  // over the page the way the device composites them.
  group('composited AppButton states (REQ-A11Y-002, REQ-DS-003)', () {
    for (final (mode, brightness) in [
      ('light', Brightness.light),
      ('dark', Brightness.dark),
    ]) {
      for (final variant in AppButtonVariant.values) {
        testWidgets('$mode ${variant.name} loading spinner reaches 3:1', (
          tester,
        ) async {
          await tester.pumpWidget(
            _host(
              AppButton(
                label: 'Save',
                variant: variant,
                isLoading: true,
                onPressed: () {},
              ),
              brightness,
            ),
          );

          final state = _renderedButton(tester);
          final spinner = tester.widget<CircularProgressIndicator>(
            find.byType(CircularProgressIndicator),
          );
          final ratio = contrastRatio(
            _composite(spinner.color!, state.fill, state.page, state.opacity),
            _composite(state.fill, state.page, state.page, state.opacity),
          );

          expect(
            ratio,
            greaterThanOrEqualTo(3.0),
            reason:
                '$mode ${variant.name} loading spinner is '
                '${ratio.toStringAsFixed(2)}:1 at opacity ${state.opacity}',
          );
        });
      }

      testWidgets('$mode loading is not rendered as disabled', (tester) async {
        await tester.pumpWidget(
          _host(
            AppButton(label: 'Save', isLoading: true, onPressed: () {}),
            brightness,
          ),
        );
        final loading = _renderedButton(tester).opacity;

        await tester.pumpWidget(
          _host(const AppButton(label: 'Save', onPressed: null), brightness),
        );
        final disabled = _renderedButton(tester).opacity;

        expect(loading, 1.0);
        expect(disabled, AppOpacity.disabled);
      });
    }
  });
}

Widget _host(Widget child, Brightness brightness) => MaterialApp(
  theme: brightness == Brightness.light ? AppTheme.light() : AppTheme.dark(),
  home: Scaffold(body: Center(child: child)),
);

/// The opacity, fill and page colour actually used to paint the button.
///
/// Only [Opacity] widgets that sit between the button and its fill count:
/// those fade the whole painted layer. An Opacity elsewhere inside the button
/// (for example on the label hidden while loading) paints nothing over the
/// fill or the spinner and must not be multiplied in.
({double opacity, Color fill, Color page}) _renderedButton(
  WidgetTester tester,
) {
  final button = find.byType(AppButton);
  final fillFinder = find
      .descendant(of: button, matching: find.byType(Material))
      .first;
  final opacity = _opacityBetween(tester, button, fillFinder);

  // The composite model assumes the spinner is painted at full strength
  // inside that layer. Fail loudly if something fades it separately.
  final spinner = find.byType(CircularProgressIndicator);
  if (spinner.evaluate().isNotEmpty) {
    expect(
      _opacityBetween(tester, fillFinder, spinner),
      1.0,
      reason: 'the spinner is faded independently of its fill',
    );
  }

  final fill = tester.widget<Material>(fillFinder).color!;
  final page = Theme.of(tester.element(button)).scaffoldBackgroundColor;
  return (opacity: opacity, fill: fill, page: page);
}

/// Product of the [Opacity] widgets below [outer] that are ancestors of
/// [inner] — the fade actually applied to what [inner] paints.
double _opacityBetween(WidgetTester tester, Finder outer, Finder inner) {
  return tester
      .widgetList<Opacity>(
        find.ancestor(
          of: inner,
          matching: find.descendant(of: outer, matching: find.byType(Opacity)),
        ),
      )
      .fold<double>(1, (product, o) => product * o.opacity);
}

/// [paint] drawn over [under] inside a layer, and that layer composited at
/// [opacity] over [page] — sRGB source-over, as the device renders it.
Color _composite(Color paint, Color under, Color page, double opacity) {
  double channel(double p, double u, double pg) {
    final inLayer =
        paint.a * p + (1 - paint.a) * (under.a * u + (1 - under.a) * pg);
    return opacity * inLayer + (1 - opacity) * pg;
  }

  return Color.from(
    alpha: 1,
    red: channel(paint.r, under.r, page.r),
    green: channel(paint.g, under.g, page.g),
    blue: channel(paint.b, under.b, page.b),
  );
}
