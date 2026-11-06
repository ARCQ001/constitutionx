// Accessibility of Learn, Profile and registration — REQ-A11Y-002,
// REQ-A11Y-003, REQ-A11Y-004, REQ-A11Y-005, REQ-A11Y-008; REQ-UIX-013.
//
// The whole app over scripted APIs, in both themes: every new screen meets
// flutter_test's contrast, touch-target and labelling guidelines as rendered.
// At 200% text on a narrow phone (320 dp), with very long titles, nothing
// overflows and every action stays reachable. Titles are headers, and a
// module or linked Article reads as one sentence.

import 'package:constitutionx/core/routing/app_router.dart';
import 'package:constitutionx/features/learn/data/learn_remote_data_source.dart';
import 'package:constitutionx/features/learn/presentation/learn_module_screen.dart';
import 'package:constitutionx/features/learn/presentation/learn_screen.dart';
import 'package:constitutionx/shared/components/app_button.dart';
import 'package:dio/dio.dart';
import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

import '../support/fake_api_adapter.dart';
import '../support/fake_auth_app.dart';
import '../support/learn_api.dart';
import '../support/part_iii_api.dart';

final _longTitle =
    'Fixture module with a deliberately long printed sub-heading that wraps '
    'across several lines on a narrow phone [and keeps its brackets]';

Map<String, Object?> get _profile => {
  'data': {
    'id': 'fixture-user',
    'email': 'a.very.long.fixture.address.for.wrapping@example.test',
    'display_name': 'Fixture Reader With A Long Display Name For Wrapping',
    'timezone_offset_minutes': 330,
    'created_at': '2026-10-01T12:00:00Z',
  },
  'meta': <String, Object?>{},
};

void _script(FakeApiAdapter api) {
  scriptPartIII(api);
  scriptLearn(api);
  api
    ..on('GET', '/auth/me', (_) => json(200, _profile))
    ..on('GET', learnModulesPath, (_) {
      final page = modulesPage([1, 2, 3]);
      final items = [...(page['data']! as List<Object?>)];
      items[0] = moduleItem(1, title: _longTitle);
      return json(200, {...page, 'data': items});
    })
    ..on('GET', modulePath(1), (_) {
      final detail = moduleDetail(1);
      final data = {...(detail['data']! as Map<String, Object?>)};
      data['title'] = _longTitle;
      return json(200, {...detail, 'data': data});
    });
}

Future<FakeAuthApp> _start(
  WidgetTester tester,
  String location, {
  bool signedIn = true,
  Brightness brightness = Brightness.light,
  double textScale = 1,
  double width = 412,
}) async {
  tester.platformDispatcher.platformBrightnessTestValue = brightness;
  tester.platformDispatcher.textScaleFactorTestValue = textScale;
  addTearDown(tester.platformDispatcher.clearAllTestValues);
  // [width] dp wide and 800 dp tall, at three physical pixels per dp.
  tester.view
    ..physicalSize = Size(width * 3, 2400)
    ..devicePixelRatio = 3;
  addTearDown(tester.view.reset);
  final app = await FakeAuthApp.start(signedIn: signedIn);
  _script(app.api);
  await tester.pumpWidget(app.widget);
  await tester.pumpAndSettle();
  appRouter(tester).go(location);
  await tester.pumpAndSettle();
  return app;
}

/// No exception was thrown; an overflow says which widget overflowed.
void _expectNoException(WidgetTester tester) {
  final error = tester.takeException();
  expect(
    error,
    isNull,
    reason: error is FlutterError ? error.toStringDeep() : '$error',
  );
}

/// Module [order]'s row in the Learn list.
Finder _moduleRow(int order) => find.byWidgetPredicate(
  (widget) =>
      widget is LearnModuleListItem && widget.module.orderIndex == order,
  skipOffstage: false,
);

Future<void> _meetsAll(WidgetTester tester) async {
  await expectLater(tester, meetsGuideline(androidTapTargetGuideline));
  await expectLater(tester, meetsGuideline(iOSTapTargetGuideline));
  await expectLater(tester, meetsGuideline(labeledTapTargetGuideline));
  await expectLater(tester, meetsGuideline(textContrastGuideline));
}

final _screens = <String, (String, bool)>{
  'the Learn list': (AppRoutes.learn, true),
  'a Learn module': (AppRoutes.learnModule(moduleId(1)), true),
  'Profile': (AppRoutes.profile, true),
  'Edit profile': (AppRoutes.editProfile, true),
  'Delete account': (AppRoutes.deleteAccount, true),
  'registration': (AppRoutes.register, false),
};

/// The narrow phone, in dp.
const _narrow = 320.0;

void main() {
  for (final brightness in Brightness.values) {
    for (final MapEntry(key: name, value: (location, signedIn))
        in _screens.entries) {
      testWidgets('${brightness.name}: $name meets the contrast, touch-target '
          'and labelling guidelines', (tester) async {
        final handle = tester.ensureSemantics();
        if (location == AppRoutes.editProfile) {
          // Edit starts from the profile Profile has read.
          await _start(tester, AppRoutes.profile, brightness: brightness);
          appRouter(tester).push(location);
          await tester.pumpAndSettle();
        } else {
          await _start(
            tester,
            location,
            signedIn: signedIn,
            brightness: brightness,
          );
        }

        _expectNoException(tester);
        await _meetsAll(tester);
        handle.dispose();
      });
    }
  }

  for (final MapEntry(key: name, value: (location, signedIn))
      in _screens.entries) {
    testWidgets('$name at 200% text on a 320 dp phone: no overflow, every '
        'action reachable (REQ-A11Y-005)', (tester) async {
      if (location == AppRoutes.editProfile) {
        await _start(tester, AppRoutes.profile, textScale: 2, width: _narrow);
        appRouter(tester).push(location);
        await tester.pumpAndSettle();
      } else {
        await _start(
          tester,
          location,
          signedIn: signedIn,
          textScale: 2,
          width: _narrow,
        );
      }

      _expectNoException(tester);
      // The last action on each screen can be scrolled to and seen.
      final buttons = find.byType(AppButton);
      if (buttons.evaluate().isNotEmpty) {
        await tester.ensureVisible(buttons.last);
        await tester.pumpAndSettle();
        _expectNoException(tester);
      }
    });
  }

  testWidgets('a module\'s title is a header, and its rows read as one '
      'sentence each (REQ-A11Y-008)', (tester) async {
    final handle = tester.ensureSemantics();
    await _start(tester, AppRoutes.learn);
    // The Constitution entry comes first (ADR 0019): the row may be below it.
    await tester.scrollUntilVisible(
      _moduleRow(2),
      100,
      scrollable: find.byType(Scrollable).last,
    );
    await tester.pumpAndSettle();

    expect(
      tester.getSemantics(_moduleRow(2)),
      isSemantics(
        label:
            'Module 2, Fixture module 2, Fixture topic, 5 Articles, '
            'Verified source',
        isButton: true,
        hasTapAction: true,
      ),
    );
    await tester.ensureVisible(_moduleRow(2));
    await tester.pumpAndSettle();
    await tester.tap(_moduleRow(2));
    await tester.pumpAndSettle();

    expect(find.byType(LearnModuleScreen), findsOneWidget);
    expect(
      tester.getSemantics(find.text('Fixture module 2')),
      isSemantics(isHeader: true),
    );
    final first = tester.getSemantics(find.byType(LinkedArticleItem).first);
    expect(first.label, startsWith('Article 14, '));
    expect(first.label, endsWith('. Opens the Article.'));
    expect(first, isSemantics(isButton: true, hasTapAction: true));
    handle.dispose();
  });

  testWidgets('the loading skeletons announce themselves once, not their '
      'placeholder shapes', (tester) async {
    final handle = tester.ensureSemantics();
    final app = await FakeAuthApp.start();
    _script(app.api);
    // Never answered, so the skeleton stays.
    app.api.on(
      'GET',
      learnModulesPath,
      (_) => Completer<ResponseBody>().future,
    );
    await tester.pumpWidget(app.widget);
    await tester.pumpAndSettle();
    appRouter(tester).go(AppRoutes.learn);
    await tester.pump();
    await tester.pump(const Duration(milliseconds: 100));

    expect(find.bySemanticsLabel('Loading modules'), findsOneWidget);
    handle.dispose();
  });
}
