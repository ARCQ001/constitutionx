// "Write your own decision" and "Understand your role" — section 19 with the
// Scenario Engine (proposed contract). The whole app over the real repository
// and network stack; only the transport is scripted. Every string is a fixture.

import 'package:constitutionx/core/routing/app_router.dart';
import 'package:constitutionx/features/role_play/data/remote_role_play_repository.dart';
import 'package:constitutionx/features/role_play/data/role_play_wire.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

import '../support/fake_api_adapter.dart';
import '../support/fake_auth_app.dart';
import '../support/fake_token_store.dart';
import '../support/part_iii_api.dart';
import '../support/progress_api.dart';
import '../support/progress_fakes.dart';

Map<String, Object?> _scenario() => {
  'id': 'scenario-1',
  'role_id': 'role-1',
  'role_name': 'Fixture office',
  'title': 'Fixture scenario',
  'description': 'Fixture description',
  'version': '1',
};

Map<String, Object?> _session({bool? custom}) => {
  'id': 'session-1',
  'scenario': _scenario(),
  'status': 'active',
  'session_score': 0,
  'started_at': '2026-10-19T09:00:00Z',
  'completed_at': null,
  'current_node': {
    'id': 'node-1',
    'situation': 'Fixture situation',
    'is_terminal': false,
    'options': [
      {'id': 'opt-1', 'title': 'Fixture option', 'action': 'Fixture action'},
    ],
  },
  'steps': <Object?>[],
  'notice': 'Fixture notice.',
  'score_meaning': 'Fixture meaning.',
  'custom_decisions': ?custom,
};

Map<String, Object?> _citation() => {
  'citation_id': 'c-1',
  'chunk_id': 'chunk-1',
  'source_id': 'source-1',
  'document': 'Fixture document',
  'authority': 'Fixture authority',
  'version': 'fixture',
  'article': '75',
  'part': 'V',
  'clause': '(5)',
  'page': 35,
  'media_id': null,
  'start_seconds': null,
  'effective_date': null,
};

Map<String, Object?> _assessment({
  String verdict = 'not_allowed',
  int score = -1,
  String next = 'choose_an_option',
}) => {
  'verdict': verdict,
  'label': 'Fixture overall label',
  'reason': verdict == 'cannot_determine' ? 'missing_facts' : null,
  'summary': 'Fixture summary sentence.',
  'clauses': [
    {
      'clause': 'Article 75(1)',
      'action': 'Fixture action',
      'result': 'allowed',
      'why': 'Fixture procedural paraphrase.',
      'conditions': <Object?>[],
      'compliant_alternative': null,
      'questions': <Object?>[],
      'citations': [_citation()],
    },
    {
      'clause': 'Article 75(1A)',
      'action': 'Fixture size action',
      'result': 'not_allowed',
      'why': 'Fixture size paraphrase.',
      'conditions': ['Fixture condition one'],
      'compliant_alternative': 'Fixture alternative.',
      'questions': <Object?>[],
      'citations': [_citation()],
    },
  ],
  'outside_coverage': <Object?>[],
  'situation_facts': [
    {
      'key': 'house_members',
      'value': 540,
      'statement': 'Fixture situation fact. 540.',
    },
  ],
  'conflicts': <Object?>[],
  'assumptions_not_used': <Object?>[],
  'questions': <Object?>[],
  'model_explanation': 'Fixture model wording.',
  'learned': ['Fixture lesson about the role.'],
  'score_delta': score,
  'next_action': next,
  'next_action_text': 'Fixture next step.',
  'notice': 'Fixture educational notice.',
};

Map<String, Object?> _assessed({
  String verdict = 'not_allowed',
  int score = -1,
  String next = 'choose_an_option',
  bool emergency = false,
}) => {
  'data': {
    'assessment': emergency
        ? null
        : _assessment(verdict: verdict, score: score, next: next),
    'emergency': emergency ? 'Fixture: call 112 now.' : null,
    'step': null,
    'session': _session(custom: true),
    'xp_awarded': 0,
  },
  'meta': {'replayed': false},
};

Future<FakeAuthApp> _open(WidgetTester tester, {bool? custom}) async {
  final app = await FakeAuthApp.start(
    access: jwtFor('user-a'),
    overrides: noProgress,
  );
  app.api
    ..on(
      'GET',
      rolePlayScenariosPath,
      (_) => json(200, {
        'data': [_scenario()],
        'meta': <String, Object?>{},
      }),
    )
    ..on(
      'POST',
      rolePlaySessionsPath,
      (_) => json(201, {
        'data': _session(custom: custom),
        'meta': {'resumed': false},
      }),
    );
  await tester.pumpWidget(app.widget);
  await tester.pumpAndSettle();
  appRouter(tester).push(AppRoutes.rolePlay('scenario-1'));
  await tester.pumpAndSettle();
  return app;
}

Future<void> _write(WidgetTester tester, String text) async {
  final field = find.byType(TextField);
  await tester.ensureVisible(field);
  await tester.enterText(field, text);
  final submit = find.text('Assess my decision');
  await tester.ensureVisible(submit);
  await tester.pumpAndSettle();
  await tester.tap(submit);
  await tester.pumpAndSettle();
}

void main() {
  testWidgets('no written decision unless the session offers it', (
    tester,
  ) async {
    await _open(tester);
    expect(find.text('Fixture situation'), findsOneWidget);
    expect(find.text('Write your own decision'), findsNothing);
  });

  testWidgets(
    'a written decision shows every clause and an explicit next step',
    (tester) async {
      final app = await _open(tester, custom: true);
      app.api.on(
        'POST',
        rolePlayCustomDecisionsPath('session-1'),
        (_) => json(201, _assessed()),
      );

      await _write(tester, 'Fixture decision text');

      expect(find.text('Fixture overall label'), findsOneWidget);
      expect(find.text('Fixture summary sentence.'), findsOneWidget);
      expect(find.text('Allowed under this clause'), findsOneWidget);
      expect(find.text('Not allowed under this clause'), findsOneWidget);
      expect(find.text('Why: Fixture size paraphrase.'), findsOneWidget);
      expect(find.text('• Fixture condition one'), findsOneWidget);
      expect(
        find.text('A compliant alternative: Fixture alternative.'),
        findsOneWidget,
      );
      expect(find.text('• Fixture situation fact. 540.'), findsOneWidget);
      expect(
        find.text('In plain words (AI-assisted): Fixture model wording.'),
        findsOneWidget,
      );
      expect(find.text('• Fixture lesson about the role.'), findsOneWidget);
      expect(find.text('Educational points: -1'), findsOneWidget);
      expect(find.text('Fixture next step.'), findsOneWidget);
      expect(find.text('Fixture educational notice.'), findsOneWidget);
    },
  );

  testWidgets('an emergency shows only the help message', (tester) async {
    final app = await _open(tester, custom: true);
    app.api.on(
      'POST',
      rolePlayCustomDecisionsPath('session-1'),
      (_) => json(200, _assessed(emergency: true)),
    );
    await _write(tester, 'Fixture decision text');
    expect(find.text('Fixture: call 112 now.'), findsOneWidget);
    expect(find.text('Fixture overall label'), findsNothing);
  });

  test('a written step in history decodes with its assessment', () {
    final session = {
      ..._session(custom: true),
      'steps': [
        {
          'id': 'step-w',
          'option_id': null,
          'option_title': null,
          'status': null,
          'explanation': 'Fixture summary sentence.',
          'consequence': 'Fixture next step.',
          'citations': [_citation()],
          'score_delta': -1,
          'created_at': '2026-10-19T09:00:00Z',
          'kind': 'written',
          'verdict': 'not_allowed',
          'assessment': _assessment(),
          'learned': ['Fixture lesson about the role.'],
        },
      ],
    };
    final parsed = sessionFromJson({'data': session});
    final step = parsed.steps.single;
    expect(step.isWritten, isTrue);
    expect(step.status, isNull);
    expect(step.assessment!.clauses, hasLength(2));
  });

  testWidgets('a decision needing clarification scores nothing', (
    tester,
  ) async {
    final app = await _open(tester, custom: true);
    app.api.on(
      'POST',
      rolePlayCustomDecisionsPath('session-1'),
      (_) => json(
        201,
        _assessed(
          verdict: 'cannot_determine',
          score: 0,
          next: 'answer_questions',
        ),
      ),
    );
    await _write(tester, 'Fixture decision text');
    expect(
      find.text('No points: nothing was scored for missing facts or coverage.'),
      findsOneWidget,
    );
  });

  testWidgets('a lost answer is retried with the same key', (tester) async {
    final app = await _open(tester, custom: true);
    final keys = <String?>[];
    var lose = true;
    app.api.on('POST', rolePlayCustomDecisionsPath('session-1'), (request) {
      keys.add(request.headers['Idempotency-Key'] as String?);
      if (lose) {
        lose = false;
        offlineRoute(request);
      }
      return json(200, _assessed());
    });

    await _write(tester, 'Fixture decision text');
    await tester.ensureVisible(find.text('Try again'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Try again'));
    await tester.pumpAndSettle();

    expect(keys, hasLength(2));
    expect(keys.first, isNotNull);
    expect(keys.last, keys.first);
    expect(find.text('Fixture overall label'), findsOneWidget);
  });

  testWidgets('an unknown verdict is malformed and never shown', (
    tester,
  ) async {
    final app = await _open(tester, custom: true);
    app.api.on(
      'POST',
      rolePlayCustomDecisionsPath('session-1'),
      (_) => json(201, _assessed(verdict: 'probably_fine')),
    );
    await _write(tester, 'Fixture decision text');
    expect(find.text('Fixture overall label'), findsNothing);
  });
}
