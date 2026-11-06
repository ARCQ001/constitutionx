// Role Play — section 19 (REQ-RP-005 to 015), section 9.5, REQ-CIT-004.
//
// The whole app over the real Role Play repository and network stack; only
// the transport is scripted. Every string is a visible fixture.

import 'package:constitutionx/core/routing/app_router.dart';
import 'package:constitutionx/features/role_play/data/remote_role_play_repository.dart';
import 'package:constitutionx/features/role_play/data/role_play_wire.dart';
import 'package:constitutionx/shared/components/app_button.dart';
import 'package:flutter_test/flutter_test.dart';

import '../support/fake_api_adapter.dart';
import '../support/fake_auth_app.dart';
import '../support/fake_token_store.dart';
import '../support/part_iii_api.dart';
import '../support/progress_api.dart';
import '../support/progress_fakes.dart';

const _notice = 'Educational simulation. Fixture notice.';
const _meaning = 'Fixture score meaning; not a legal or moral judgement.';

Map<String, Object?> _scenario() => {
  'id': 'scenario-1',
  'role_id': 'role-1',
  'role_name': 'Fixture role',
  'title': 'Fixture scenario',
  'description': 'Fixture description',
  'version': '1',
};

Map<String, Object?> _citation() => {
  'citation_id': 'c-1',
  'chunk_id': 'chunk-1',
  'source_id': 'source-1',
  'document': 'Fixture document',
  'authority': 'Fixture authority',
  'version': 'fixture',
  'article': '21',
  'part': 'III',
  'clause': null,
  'page': 11,
  'media_id': null,
  'start_seconds': null,
  'effective_date': null,
};

Map<String, Object?> _step({List<Object?>? citations}) => {
  'id': 'step-1',
  'option_id': 'opt-closing',
  'option_title': 'Fixture closing option',
  'status': 'prohibited',
  'explanation': 'Fixture explanation',
  'consequence': 'Fixture consequence',
  'citations': citations ?? [_citation()],
  'score_delta': -3,
  'created_at': '2026-10-17T09:00:00Z',
};

Map<String, Object?> _session({required bool done}) => {
  'id': 'session-1',
  'scenario': _scenario(),
  'status': done ? 'completed' : 'active',
  'session_score': done ? -3 : 0,
  'started_at': '2026-10-17T09:00:00Z',
  'completed_at': done ? '2026-10-17T09:01:00Z' : null,
  'current_node': done
      ? null
      : {
          'id': 'node-1',
          'situation': 'Fixture situation',
          'is_terminal': false,
          'options': [
            {
              'id': 'opt-closing',
              'title': 'Fixture closing option',
              'action': 'Fixture action',
            },
          ],
        },
  'steps': done ? [_step()] : <Object?>[],
  'notice': _notice,
  'score_meaning': _meaning,
};

Map<String, Object?> _decision({bool replayed = false}) => {
  'data': {
    'step': _step(),
    'session': _session(done: true),
    'xp_awarded': 15,
    'xp_total': 25,
  },
  'meta': {'replayed': replayed},
};

Future<FakeAuthApp> _open(
  WidgetTester tester, {
  List<Object?>? scenarios,
}) async {
  final app = await FakeAuthApp.start(
    access: jwtFor('user-a'),
    overrides: noProgress,
  );
  app.api
    ..on(
      'GET',
      rolePlayScenariosPath,
      (_) => json(200, {
        'data': scenarios ?? [_scenario()],
        'meta': <String, Object?>{},
      }),
    )
    ..on(
      'POST',
      rolePlaySessionsPath,
      (_) => json(201, {
        'data': _session(done: false),
        'meta': {'resumed': false},
      }),
    );
  await tester.pumpWidget(app.widget);
  await tester.pumpAndSettle();
  appRouter(tester).push(AppRoutes.rolePlayList);
  await tester.pumpAndSettle();
  return app;
}

void main() {
  testWidgets('a scenario runs to completion with sources, score and XP', (
    tester,
  ) async {
    final app = await _open(tester);
    app.api.on(
      'POST',
      rolePlayDecisionsPath('session-1'),
      (_) => json(201, _decision()),
    );

    await tester.tap(find.text('Fixture scenario'));
    await tester.pumpAndSettle();
    expect(find.text(_notice), findsOneWidget); // REQ-RP-009
    expect(find.text('Fixture situation'), findsOneWidget);

    await tester.tap(find.widgetWithText(AppButton, 'Fixture closing option'));
    await tester.pumpAndSettle();

    expect(find.text('Prohibited'), findsOneWidget); // REQ-RP-007: a step
    expect(find.text('Fixture explanation'), findsOneWidget);
    expect(find.text('Article 21 · vfixture'), findsOneWidget); // REQ-CIT-004
    expect(find.text('Session score: -3'), findsOneWidget);
    expect(find.text('+15 XP'), findsOneWidget);
    expect(find.text(_meaning), findsOneWidget); // REQ-RP-015
  });

  testWidgets('a lost answer is retried with the same key, not a new one', (
    tester,
  ) async {
    final app = await _open(tester);
    var lose = true;
    app.api.on('POST', rolePlayDecisionsPath('session-1'), (request) {
      if (lose) {
        lose = false;
        offlineRoute(request);
      }
      return json(200, _decision(replayed: true));
    });

    await tester.tap(find.text('Fixture scenario'));
    await tester.pumpAndSettle();
    await tester.tap(find.widgetWithText(AppButton, 'Fixture closing option'));
    await tester.pumpAndSettle();
    expect(find.widgetWithText(AppButton, 'Try again'), findsOneWidget);

    await tester.tap(find.widgetWithText(AppButton, 'Try again'));
    await tester.pumpAndSettle();

    final keys = {
      for (final request in app.api.requests)
        if (request.path.endsWith('/decisions'))
          request.headers['Idempotency-Key'],
    };
    expect(keys, hasLength(1));
    expect(find.text('Session score: -3'), findsOneWidget);
  });

  testWidgets('no served scenario is the empty state', (tester) async {
    await _open(tester, scenarios: const []);
    expect(find.text('No scenarios yet'), findsOneWidget);
  });

  test('an outcome without sources is malformed and never shown', () {
    expect(
      () => decisionFromJson({
        'data': {
          'step': _step(citations: const []),
          'session': _session(done: true),
          'xp_awarded': 0,
          'xp_total': 0,
        },
        'meta': {'replayed': false},
      }),
      throwsFormatException,
    );
  });

  test('an unknown outcome status is malformed', () {
    final step = _step()..['status'] = 'maybe';
    expect(
      () => decisionFromJson({
        'data': {
          'step': step,
          'session': _session(done: true),
          'xp_awarded': 0,
          'xp_total': 0,
        },
        'meta': {'replayed': false},
      }),
      throwsFormatException,
    );
  });
}
