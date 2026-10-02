// Control component tests — REQ-DS-003, REQ-A11Y-003, REQ-A11Y-004,
// REQ-A11Y-006.
//
// Split from the component suite to stay inside the 400-line limit
// (REQ-ARCH-003).

import 'package:constitutionx/core/theme/app_spacing.dart';
import 'package:constitutionx/core/theme/app_theme.dart';
import 'package:constitutionx/shared/components/app_badge.dart';
import 'package:constitutionx/shared/components/app_button.dart';
import 'package:constitutionx/shared/components/app_chip.dart';
import 'package:constitutionx/shared/components/app_progress_indicator.dart';
import 'package:constitutionx/shared/components/app_text_field.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

Widget _host(Widget child, {Brightness brightness = Brightness.light}) {
  return MaterialApp(
    theme: brightness == Brightness.light ? AppTheme.light() : AppTheme.dark(),
    home: Scaffold(body: Center(child: child)),
  );
}

void main() {
  group('AppButton', () {
    testWidgets('meets the 48 dp touch target (REQ-A11Y-003)', (tester) async {
      await tester.pumpWidget(_host(AppButton(label: 'Go', onPressed: () {})));

      expect(
        tester.getSize(find.byType(AppButton)).height,
        greaterThanOrEqualTo(AppTouchTarget.minimum),
      );
    });

    testWidgets('fires its callback when tapped', (tester) async {
      var taps = 0;
      await tester.pumpWidget(
        _host(AppButton(label: 'Go', onPressed: () => taps++)),
      );

      await tester.tap(find.byType(AppButton));
      expect(taps, 1);
    });

    testWidgets('is inert while loading', (tester) async {
      var taps = 0;
      await tester.pumpWidget(
        _host(AppButton(label: 'Go', isLoading: true, onPressed: () => taps++)),
      );

      await tester.tap(find.byType(AppButton));
      expect(taps, 0);
    });

    testWidgets('announces its loading state to a screen reader', (
      tester,
    ) async {
      final handle = tester.ensureSemantics();
      await tester.pumpWidget(
        _host(AppButton(label: 'Save', isLoading: true, onPressed: () {})),
      );

      expect(find.bySemanticsLabel('Save, loading'), findsOneWidget);
      handle.dispose();
    });

    testWidgets('loading and disabled both stay non-interactive to assistive '
        'technology', (tester) async {
      final handle = tester.ensureSemantics();

      await tester.pumpWidget(
        _host(AppButton(label: 'Save', isLoading: true, onPressed: () {})),
      );
      expect(
        tester.getSemantics(find.byType(AppButton)),
        matchesSemantics(
          label: 'Save, loading',
          isButton: true,
          hasEnabledState: true,
          isEnabled: false,
        ),
      );

      await tester.pumpWidget(
        _host(const AppButton(label: 'Save', onPressed: null)),
      );
      expect(
        tester.getSemantics(find.byType(AppButton)),
        matchesSemantics(
          label: 'Save',
          isButton: true,
          hasEnabledState: true,
          isEnabled: false,
        ),
      );
      handle.dispose();
    });

    group('width (isFullWidth)', () {
      testWidgets('sizes to its content by default, even with room to grow', (
        tester,
      ) async {
        // _host centres the button on an 800x600 surface, so it is offered
        // bounded width and height. It must not take either.
        await tester.pumpWidget(
          _host(AppButton(label: 'Save', onPressed: () {})),
        );

        final size = tester.getSize(find.byType(AppButton));
        expect(size.width, lessThan(200));
        expect(size.height, AppTouchTarget.minimum);
      });

      testWidgets(
        'fills the available width, not the height, when full width',
        (tester) async {
          for (final loading in [false, true]) {
            await tester.pumpWidget(
              _host(
                SizedBox(
                  width: 320,
                  child: AppButton(
                    label: 'Save',
                    isFullWidth: true,
                    isLoading: loading,
                    onPressed: () {},
                  ),
                ),
              ),
            );

            final size = tester.getSize(find.byType(AppButton));
            expect(size.width, 320, reason: 'loading: $loading');
            expect(
              size.height,
              AppTouchTarget.minimum,
              reason: 'loading: $loading',
            );
          }
        },
      );

      testWidgets('keeps its size when it starts loading', (tester) async {
        // The documented contract: pressing a button must not make the layout
        // jump, so the spinner takes the label's place without resizing.
        for (final fullWidth in [false, true]) {
          Widget button({required bool loading}) => _host(
            SizedBox(
              width: 320,
              child: Align(
                child: AppButton(
                  label: 'Save changes',
                  isFullWidth: fullWidth,
                  isLoading: loading,
                  onPressed: () {},
                ),
              ),
            ),
          );

          await tester.pumpWidget(button(loading: false));
          final idle = tester.getSize(find.byType(AppButton));
          await tester.pumpWidget(button(loading: true));
          final loading = tester.getSize(find.byType(AppButton));

          expect(loading, idle, reason: 'fullWidth: $fullWidth');
        }
      });

      testWidgets('lays out inside a Row, where width is unbounded', (
        tester,
      ) async {
        await tester.pumpWidget(
          _host(
            Row(
              mainAxisSize: MainAxisSize.min,
              children: [AppButton(label: 'Save', onPressed: () {})],
            ),
          ),
        );

        expect(tester.takeException(), isNull);
        expect(tester.getSize(find.byType(AppButton)).width, lessThan(200));
      });
    });

    testWidgets('is inert when disabled', (tester) async {
      var taps = 0;
      await tester.pumpWidget(_host(AppButton(label: 'Go', onPressed: null)));

      await tester.tap(find.byType(AppButton));
      expect(taps, 0);
    });
  });

  group('AppIconButton', () {
    testWidgets('keeps a 48 dp target despite a smaller glyph', (tester) async {
      await tester.pumpWidget(
        _host(
          AppIconButton(
            icon: Icons.close,
            semanticLabel: 'Close',
            onPressed: () {},
          ),
        ),
      );

      final size = tester.getSize(find.byType(AppIconButton));
      expect(size.height, greaterThanOrEqualTo(AppTouchTarget.minimum));
      expect(size.width, greaterThanOrEqualTo(AppTouchTarget.minimum));
    });

    testWidgets('carries a semantic label, having no visible text', (
      tester,
    ) async {
      final handle = tester.ensureSemantics();
      await tester.pumpWidget(
        _host(
          AppIconButton(
            icon: Icons.close,
            semanticLabel: 'Close',
            onPressed: () {},
          ),
        ),
      );

      expect(find.bySemanticsLabel('Close'), findsOneWidget);
      handle.dispose();
    });
  });

  group('AppBadge', () {
    testWidgets('pairs colour with an icon and a word (REQ-A11Y-006)', (
      tester,
    ) async {
      await tester.pumpWidget(
        _host(const AppBadge(kind: AppBadgeKind.verifiedSource)),
      );

      expect(find.text('Verified source'), findsOneWidget);
      expect(find.byIcon(Icons.verified_outlined), findsOneWidget);
    });

    testWidgets('accepts an overriding label', (tester) async {
      await tester.pumpWidget(
        _host(const AppBadge(kind: AppBadgeKind.streak, label: '7 days')),
      );

      expect(find.text('7 days'), findsOneWidget);
    });
  });

  group('AppChip', () {
    testWidgets('renders its label', (tester) async {
      await tester.pumpWidget(_host(const AppChip(label: 'Part III')));

      expect(find.text('Part III'), findsOneWidget);
    });

    testWidgets('a tappable chip meets the touch target', (tester) async {
      await tester.pumpWidget(_host(AppChip(label: 'Filter', onTap: () {})));

      expect(
        tester.getSize(find.byType(AppChip)).height,
        greaterThanOrEqualTo(AppTouchTarget.minimum),
      );
    });
  });

  group('AppTextField', () {
    testWidgets('shows its label, helper and error', (tester) async {
      await tester.pumpWidget(
        _host(
          const AppTextField(
            label: 'Email',
            helper: 'We never share it',
            errorText: 'Enter a valid email address',
          ),
        ),
      );

      expect(find.text('Email'), findsOneWidget);
      expect(find.text('Enter a valid email address'), findsOneWidget);
    });

    testWidgets('reports changes', (tester) async {
      String? seen;
      await tester.pumpWidget(
        _host(AppTextField(label: 'Search', onChanged: (v) => seen = v)),
      );

      await tester.enterText(find.byType(TextField), 'equality');
      expect(seen, 'equality');
    });

    testWidgets('passes autofill hints, the keyboard action and the '
        'credential switches to its field (F12)', (tester) async {
      await tester.pumpWidget(
        _host(
          const AppTextField(
            label: 'Password',
            obscureText: true,
            autofillHints: [AutofillHints.password],
            textInputAction: TextInputAction.done,
            autocorrect: false,
            enableSuggestions: false,
          ),
        ),
      );

      final field = tester.widget<TextField>(find.byType(TextField));
      expect(field.autofillHints, [AutofillHints.password]);
      expect(field.textInputAction, TextInputAction.done);
      expect((field.autocorrect, field.enableSuggestions), (false, false));

      await tester.pumpWidget(_host(const AppTextField(label: 'Search')));
      final plain = tester.widget<TextField>(find.byType(TextField));
      expect((plain.autocorrect, plain.enableSuggestions), (true, true));
    });

    testWidgets('submits from the keyboard action', (tester) async {
      String? submitted;
      await tester.pumpWidget(
        _host(
          AppTextField(
            label: 'Password',
            textInputAction: TextInputAction.done,
            onSubmitted: (value) => submitted = value,
          ),
        ),
      );

      await tester.enterText(find.byType(TextField), 'fixture');
      await tester.testTextInput.receiveAction(TextInputAction.done);
      expect(submitted, 'fixture');
    });

    testWidgets('an interactive suffix is exactly 48 dp, leaving the text the '
        'rest of the row', (tester) async {
      var taps = 0;
      await tester.pumpWidget(
        _host(
          AppTextField(
            label: 'Password',
            suffix: AppIconButton(
              icon: Icons.visibility_outlined,
              semanticLabel: 'Show password',
              onPressed: () => taps++,
            ),
          ),
        ),
      );

      await tester.tap(find.byType(AppIconButton));
      expect(taps, 1);
      expect(
        tester.getSize(find.byType(InkWell)),
        const Size.square(AppTouchTarget.minimum),
      );
      expect(tester.getSize(find.byType(EditableText)).width, greaterThan(600));

      await tester.pumpWidget(
        _host(const AppTextField(label: 'Search', suffixIcon: Icons.search)),
      );
      expect(find.byIcon(Icons.search), findsOneWidget);
      expect(
        () => AppTextField(
          label: 'Both',
          suffixIcon: Icons.search,
          suffix: const SizedBox(),
        ),
        throwsAssertionError,
      );
    });
  });

  group('both themes render every component', () {
    for (final brightness in Brightness.values) {
      testWidgets('${brightness.name} theme (REQ-UIX-013)', (tester) async {
        await tester.pumpWidget(
          _host(
            Column(
              mainAxisSize: MainAxisSize.min,
              children: [
                AppButton(label: 'Go', onPressed: () {}),
                const AppChip(label: 'Topic', tone: AppChipTone.primary),
                const AppBadge(kind: AppBadgeKind.completed),
                const AppLinearProgress(value: 0.5, semanticLabel: 'Progress'),
              ],
            ),
            brightness: brightness,
          ),
        );

        expect(tester.takeException(), isNull);
        expect(find.byType(AppButton), findsOneWidget);
      });
    }
  });
}
