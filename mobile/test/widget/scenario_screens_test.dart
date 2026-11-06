// Scenario Engine — section 18 (REQ-SCN-002–009) over the real repository and network stack;
// only the transport is scripted. Every string is a visible fixture.

import 'package:constitutionx/core/routing/app_router.dart';
import 'package:constitutionx/features/scenario_engine/data/scenario_api.dart';
import 'package:dio/dio.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

import '../support/constitution_api.dart';
import '../support/fake_api_adapter.dart';
import '../support/fake_auth_app.dart';
import '../support/fake_token_store.dart';
import '../support/learn_api.dart';
import '../support/part_iii_api.dart';
import '../support/progress_fakes.dart';

Map<String, Object?> _result({
  String status = 'permitted',
  Map<String, Object?> extension = const {},
}) => {
  'situation_summary': 'Fixture summary.',
  'facts': [
    {
      'key': 'arrested',
      'value': true,
      'state': 'provided',
      'evidence_span': 'was arrested',
    },
  ],
  'identified_issues': <Object?>[],
  'applicable_provisions': <Object?>[],
  'options': [
    {
      'title': 'Fixture option',
      'description': 'Fixture description.',
      'status': status,
      'preconditions': <Object?>[],
      'rule_id': 'r-1',
      'citations': <Object?>[],
      ...extension,
    },
  ],
  'clarifying_questions': ['Fixture question?'],
  'fact_dependencies': <Object?>[],
  'uncertainty_notes': <Object?>[],
  'disclaimer': 'Fixture disclaimer.',
};

Future<FakeAuthApp> _open(
  WidgetTester tester,
  Map<String, Object?> analysis, {
  bool withConstitution = false,
  ResponseBody Function()? analyzeResponse,
}) async {
  // with the Constitution, reading an Article records progress, so progress is real (scripted)
  final app = await FakeAuthApp.start(
    access: jwtFor('user-a'),
    overrides: withConstitution ? const [] : noProgress,
  );
  if (withConstitution) {
    scriptLearn(app.api);
    scriptConstitution(app.api);
  }
  app.api
    ..on(
      'GET',
      '/scenarios',
      (_) => json(200, {
        'data': [
          {
            'id': 's-1',
            'title': 'Fixture scenario',
            'description': 'Fixture',
            'category': null,
            'difficulty': null,
          },
        ],
        'meta': <String, Object?>{},
      }),
    )
    ..on(
      'GET',
      '/scenarios/s-1',
      (_) => json(200, {
        'data': {
          'id': 's-1',
          'title': 'Fixture scenario',
          'description': null,
          'category': null,
          'difficulty': null,
          'initial_context': null,
          'fact_questions': ['Were you arrested?'],
        },
        'meta': <String, Object?>{},
      }),
    )
    ..on(
      'POST',
      '/scenarios/analyze',
      (_) =>
          analyzeResponse?.call() ??
          json(200, {'data': analysis, 'meta': <String, Object?>{}}),
    );
  await tester.pumpWidget(app.widget);
  await tester.pumpAndSettle();
  appRouter(tester).push(AppRoutes.scenario('s-1'));
  await tester.pumpAndSettle();
  return app;
}

Future<void> _analyze(WidgetTester tester) async {
  await tester.enterText(
    find.byType(TextField),
    'Fixture situation: I was arrested yesterday.',
  );
  await tester.tap(find.text('Explain the constitutional position'));
  await tester.pumpAndSettle();
}

void main() {
  testWidgets('a result shows the server status, questions and disclaimer', (
    tester,
  ) async {
    await _open(tester, {
      'session_id': 'x',
      'emergency': null,
      'result': _result(),
      'notice': 'Fixture notice.',
    });
    expect(find.text('• Were you arrested?'), findsOneWidget);
    await _analyze(tester);
    expect(find.text('Fixture option'), findsOneWidget);
    expect(find.text('Permitted by the cited clause'), findsOneWidget);
    expect(
      find.textContaining('not a finding that the action'),
      findsOneWidget,
    );
    expect(find.textContaining('you said'), findsOneWidget);
    expect(find.text('• Fixture question?'), findsOneWidget);
    expect(find.text('Fixture disclaimer.'), findsOneWidget);
  });

  for (final (status, label) in [
    ('conditional', 'Not decided: depends on the facts listed'),
    ('unknown', 'Not determined by these rules'),
  ]) {
    testWidgets('$status is never shown as a bare status word', (tester) async {
      await _open(tester, {
        'session_id': 'x',
        'emergency': null,
        'result': _result(status: status),
        'notice': null,
      });
      await _analyze(tester);
      expect(find.text(label), findsOneWidget);
      expect(find.text(status), findsNothing);
    });
  }

  for (final (status, extension, label, extra) in [
    (
      'conditional',
      <String, Object?>{'rule_status': 'prohibited'},
      'May be prohibited, once the listed facts are confirmed',
      null,
    ),
    (
      'unknown',
      <String, Object?>{
        'undetermined_reason': 'missing_facts',
        'questions': ['Option-specific question?'],
      },
      'Not decided yet: more information needed',
      'Option-specific question?',
    ),
    (
      'unknown',
      <String, Object?>{'undetermined_reason': 'outside_rule_set'},
      'Not determined: outside the rules checked',
      'other provisions have not',
    ),
  ]) {
    testWidgets('the optional extension gives "$label"', (tester) async {
      await _open(tester, {
        'session_id': 'x',
        'emergency': null,
        'result': _result(status: status, extension: extension),
        'notice': null,
      });
      await _analyze(tester);
      expect(find.text(label), findsOneWidget);
      if (extra != null) expect(find.textContaining(extra), findsOneWidget);
    });
  }

  test('an unexpected extension value is malformed', () {
    expect(
      () => analysisFromJson({
        'data': {
          'session_id': 'x',
          'emergency': null,
          'notice': null,
          'result': _result(
            status: 'unknown',
            extension: {'undetermined_reason': 'unsure'},
          ),
        },
      }),
      throwsFormatException,
    );
  });

  testWidgets('an emergency shows only the help message', (tester) async {
    await _open(tester, {
      'session_id': null,
      'emergency': 'Fixture: call 112 now.',
      'result': null,
      'notice': 'n',
    });
    await _analyze(tester);
    expect(find.text('Fixture: call 112 now.'), findsOneWidget);
    expect(find.text('Fixture option'), findsNothing);
  });

  test('an unknown status is malformed and never shown', () {
    expect(
      () => analysisFromJson({
        'data': {
          'session_id': 'x',
          'emergency': null,
          'result': _result(status: 'allowed'),
          'notice': 'n',
        },
      }),
      throwsFormatException,
    );
  });

  testWidgets('the list shows reviewed scenarios', (tester) async {
    final app = await FakeAuthApp.start(
      access: jwtFor('user-a'),
      overrides: noProgress,
    );
    app.api.on(
      'GET',
      '/scenarios',
      (_) => json(200, {'data': <Object?>[], 'meta': <String, Object?>{}}),
    );
    await tester.pumpWidget(app.widget);
    await tester.pumpAndSettle();
    appRouter(tester).push(AppRoutes.scenarios);
    await tester.pumpAndSettle();
    expect(find.text('No scenarios yet'), findsOneWidget);
    expect(find.byType(Scaffold), findsWidgets);
  });

  testWidgets(
    'an AI timeout keeps the situation typed and the button usable; the retry '
    'gives the result',
    (tester) async {
      var calls = 0;
      final ok = {
        'session_id': 'x',
        'emergency': null,
        'result': _result(),
        'notice': null,
      };
      await _open(
        tester,
        ok,
        analyzeResponse: () => ++calls == 1
            ? json(504, {
                'error': {
                  'code': 'AI_UPSTREAM_TIMEOUT',
                  'message': 'Fixture timeout.',
                  'request_id': 'r-1',
                  'details': <Object?>[],
                },
              })
            : json(200, {'data': ok, 'meta': <String, Object?>{}}),
      );
      await _analyze(tester);
      expect(find.text('Fixture option'), findsNothing);
      expect(
        find.text('Fixture situation: I was arrested yesterday.'),
        findsOneWidget,
      );
      final button = find.widgetWithText(
        FilledButton,
        'Explain the constitutional position',
      );
      expect(tester.widget<FilledButton>(button).onPressed, isNotNull);
      await tester.tap(button);
      await tester.pumpAndSettle();
      expect(calls, 2);
      expect(find.text('Fixture option'), findsOneWidget);
    },
  );

  testWidgets('a citation opens the cited Article in the Learn reader', (
    tester,
  ) async {
    tester.view
      ..physicalSize = const Size(1080, 4000)
      ..devicePixelRatio = 2;
    addTearDown(tester.view.reset);
    final citation = {
      'citation_id': 'c-1',
      'chunk_id': 'k-1',
      'source_id': 'source-1',
      'document': 'The Constitution of India',
      'authority': 'Fixture authority',
      'version': '2026-05-01',
      'article': '21',
    };
    final result = _result()
      ..['options'] = [
        {
          'title': 'Fixture option',
          'description': 'Fixture description.',
          'status': 'permitted',
          'preconditions': <Object?>[],
          'rule_id': 'r-1',
          'citations': [citation],
        },
      ];
    await _open(tester, {
      'session_id': 'x',
      'emergency': null,
      'result': result,
      'notice': null,
    }, withConstitution: true);
    await _analyze(tester);
    final chip = find.text('Article 21 · v2026-05-01');
    await tester.ensureVisible(chip);
    await tester.tap(chip);
    await tester.pumpAndSettle();
    expect(
      find.textContaining('Fixture clause one', findRichText: true),
      findsOneWidget,
    );
  });
}
