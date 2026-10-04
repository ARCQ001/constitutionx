// Shared controls' taps reach assistive technology — REQ-A11Y-004,
// REQ-A11Y-003; REQ-DS-003.
//
// Each tappable control replaces its children's semantics with one labelled
// node, which drops the InkWell's tap; the control gives that node the tap
// itself. So an actionable control is one node with a tap action, activated
// exactly once through semantics or by touch, and an inert one has none. An
// unlabelled list tile keeps the InkWell's own tap, which is never doubled.
//
// Split from controls_test.dart, which sits at the 400-line limit
// (REQ-ARCH-003).

import 'package:constitutionx/core/theme/app_theme.dart';
import 'package:constitutionx/shared/components/app_button.dart';
import 'package:constitutionx/shared/components/app_chip.dart';
import 'package:constitutionx/shared/components/app_list_tile.dart';
import 'package:flutter/material.dart';
import 'package:flutter/semantics.dart';
import 'package:flutter_test/flutter_test.dart';

Widget _host(Widget child) => MaterialApp(
  theme: AppTheme.light(),
  home: Scaffold(body: Center(child: child)),
);

/// How many semantics nodes on screen offer a tap action, searched across
/// the whole semantics tree.
int _tappableNodes() =>
    find.semantics.byAction(SemanticsAction.tap).evaluate().length;

/// Activates the node labelled [label] as a screen reader would.
Future<void> _activate(WidgetTester tester, String label) async {
  tester.semantics.tap(find.semantics.byLabel(label));
  await tester.pump();
}

void main() {
  group('AppButton', () {
    testWidgets('an enabled button is one node with a tap action', (
      tester,
    ) async {
      final handle = tester.ensureSemantics();
      await tester.pumpWidget(_host(AppButton(label: 'Go', onPressed: () {})));

      expect(
        tester.getSemantics(find.byType(AppButton)),
        isSemantics(
          label: 'Go',
          isButton: true,
          hasEnabledState: true,
          isEnabled: true,
          hasTapAction: true,
        ),
      );
      expect(_tappableNodes(), 1);
      handle.dispose();
    });

    testWidgets('activating it through semantics calls it exactly once', (
      tester,
    ) async {
      final handle = tester.ensureSemantics();
      var taps = 0;
      await tester.pumpWidget(
        _host(AppButton(label: 'Go', onPressed: () => taps++)),
      );

      await _activate(tester, 'Go');

      expect(taps, 1);
      handle.dispose();
    });

    testWidgets('a touch still calls it exactly once', (tester) async {
      final handle = tester.ensureSemantics();
      var taps = 0;
      await tester.pumpWidget(
        _host(AppButton(label: 'Go', onPressed: () => taps++)),
      );

      await tester.tap(find.byType(AppButton));
      await tester.pumpAndSettle();

      expect(taps, 1);
      handle.dispose();
    });

    testWidgets('a disabled button offers no tap', (tester) async {
      final handle = tester.ensureSemantics();
      await tester.pumpWidget(
        _host(const AppButton(label: 'Go', onPressed: null)),
      );

      expect(
        tester.getSemantics(find.byType(AppButton)),
        isSemantics(
          label: 'Go',
          isButton: true,
          hasEnabledState: true,
          isEnabled: false,
          hasTapAction: false,
        ),
      );
      expect(_tappableNodes(), 0);
      handle.dispose();
    });

    testWidgets('a loading button offers no tap, and is never called', (
      tester,
    ) async {
      final handle = tester.ensureSemantics();
      var taps = 0;
      await tester.pumpWidget(
        _host(AppButton(label: 'Go', isLoading: true, onPressed: () => taps++)),
      );

      expect(
        tester.getSemantics(find.byType(AppButton)),
        isSemantics(
          label: 'Go, loading',
          isButton: true,
          hasEnabledState: true,
          isEnabled: false,
          hasTapAction: false,
        ),
      );
      expect(_tappableNodes(), 0);
      expect(
        () => tester.semantics.tap(find.semantics.byLabel('Go, loading')),
        throwsStateError, // the node does not support the tap action
      );
      expect(taps, 0);
      handle.dispose();
    });
  });

  group('AppIconButton', () {
    testWidgets('an enabled icon button has a tap action, activated once', (
      tester,
    ) async {
      final handle = tester.ensureSemantics();
      var taps = 0;
      await tester.pumpWidget(
        _host(
          AppIconButton(
            icon: Icons.logout,
            semanticLabel: 'Sign out',
            onPressed: () => taps++,
          ),
        ),
      );

      expect(
        tester.getSemantics(find.byType(AppIconButton)),
        isSemantics(
          label: 'Sign out',
          isButton: true,
          isEnabled: true,
          hasTapAction: true,
        ),
      );
      expect(_tappableNodes(), 1);
      await _activate(tester, 'Sign out');
      expect(taps, 1);
      handle.dispose();
    });

    testWidgets('a disabled icon button offers no tap', (tester) async {
      final handle = tester.ensureSemantics();
      await tester.pumpWidget(
        _host(
          const AppIconButton(
            icon: Icons.logout,
            semanticLabel: 'Sign out',
            onPressed: null,
          ),
        ),
      );

      expect(
        tester.getSemantics(find.byType(AppIconButton)),
        isSemantics(
          label: 'Sign out',
          isButton: true,
          isEnabled: false,
          hasTapAction: false,
        ),
      );
      expect(_tappableNodes(), 0);
      handle.dispose();
    });
  });

  group('AppChip', () {
    testWidgets('a tappable chip has a tap action, activated once, and keeps '
        'its selected state', (tester) async {
      final handle = tester.ensureSemantics();
      var taps = 0;
      await tester.pumpWidget(
        _host(AppChip(label: 'Part III', selected: true, onTap: () => taps++)),
      );

      expect(
        tester.getSemantics(find.byType(AppChip)),
        isSemantics(
          label: 'Part III',
          isButton: true,
          isSelected: true,
          hasTapAction: true,
        ),
      );
      expect(_tappableNodes(), 1);
      await _activate(tester, 'Part III');
      expect(taps, 1);
      handle.dispose();
    });

    testWidgets('a chip without a tap is a label, not a button', (
      tester,
    ) async {
      final handle = tester.ensureSemantics();
      await tester.pumpWidget(_host(const AppChip(label: 'Part III')));

      final chip = tester.getSemantics(find.byType(AppChip));
      expect(chip, isSemantics(isButton: false, hasTapAction: false));
      expect(chip.label, isNotEmpty);
      expect(_tappableNodes(), 0);
      handle.dispose();
    });
  });

  group('AppListTile', () {
    testWidgets('a labelled tappable row reads as its label, has one tap '
        'action, and is activated once by semantics or by touch', (
      tester,
    ) async {
      final handle = tester.ensureSemantics();
      var taps = 0;
      await tester.pumpWidget(
        _host(
          AppListTile(
            title: 'Fixture title',
            subtitle: 'Fixture subtitle',
            semanticLabel: 'Fixture row, read as one sentence',
            onTap: () => taps++,
          ),
        ),
      );

      expect(
        tester.getSemantics(find.byType(AppListTile)),
        isSemantics(
          label: 'Fixture row, read as one sentence',
          isButton: true,
          hasTapAction: true,
        ),
      );
      expect(_tappableNodes(), 1);
      await _activate(tester, 'Fixture row, read as one sentence');
      expect(taps, 1);
      await tester.tap(find.byType(AppListTile));
      await tester.pumpAndSettle();
      expect(taps, 2);
      handle.dispose();
    });

    testWidgets("an unlabelled tappable row keeps the InkWell's tap as its "
        'only tappable node', (tester) async {
      final handle = tester.ensureSemantics();
      var taps = 0;
      await tester.pumpWidget(
        _host(AppListTile(title: 'Plain row', onTap: () => taps++)),
      );

      expect(_tappableNodes(), 1);
      await _activate(tester, 'Plain row');
      expect(taps, 1);
      handle.dispose();
    });

    for (final label in ['Inert row, labelled', null]) {
      testWidgets('a row without a tap is not a button '
          '(${label == null ? 'unlabelled' : 'labelled'})', (tester) async {
        final handle = tester.ensureSemantics();
        await tester.pumpWidget(
          _host(AppListTile(title: 'Inert row', semanticLabel: label)),
        );

        expect(
          tester.getSemantics(find.byType(AppListTile)),
          isSemantics(isButton: false, hasTapAction: false),
        );
        expect(_tappableNodes(), 0);
        handle.dispose();
      });
    }
  });
}
