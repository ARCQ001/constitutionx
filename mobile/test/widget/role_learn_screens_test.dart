// Role learning — section 19: verified roles, their powers and limits with the
// Articles they rest on, then the role's practice scenarios. The whole app over
// the real repository and network stack; only the transport is scripted.

import 'package:constitutionx/core/routing/app_router.dart';
import 'package:constitutionx/features/role_play/data/remote_role_play_repository.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

import '../support/fake_api_adapter.dart';
import '../support/fake_auth_app.dart';
import '../support/fake_token_store.dart';
import '../support/part_iii_api.dart';
import '../support/progress_fakes.dart';

Map<String, Object?> _role({List<Object?>? powers}) => {
  'id': 'role-1',
  'name': 'Fixture office',
  'description': 'Fixture role description.',
  'constitutional_basis': 'Fixture basis, Article 75.',
  'powers':
      powers ??
      [
        {
          'title': 'Fixture power',
          'description': 'Fixture power description.',
          'article_refs': ['74', '78'],
          'citation_chunk_id': null,
        },
      ],
  'limitations': [
    {
      'title': 'Fixture limit',
      'description': 'Fixture limit description.',
      'article_refs': ['75'],
      'citation_chunk_id': null,
    },
  ],
};

Map<String, Object?> _scenario(String id, String role) => {
  'id': id,
  'role_id': 'role-x',
  'role_name': role,
  'title': 'Scenario for $role',
  'description': 'Fixture',
  'version': '1',
};

Future<FakeAuthApp> _open(WidgetTester tester, List<Object?> roles) async {
  final app = await FakeAuthApp.start(
    access: jwtFor('user-a'),
    overrides: noProgress,
  );
  app.api
    ..on(
      'GET',
      rolePlayRolesPath,
      (_) => json(200, {'data': roles, 'meta': <String, Object?>{}}),
    )
    ..on(
      'GET',
      rolePlayScenariosPath,
      (_) => json(200, {
        'data': [
          _scenario('s-1', 'Fixture office'),
          _scenario('s-2', 'Another office'),
        ],
        'meta': <String, Object?>{},
      }),
    );
  await tester.pumpWidget(app.widget);
  await tester.pumpAndSettle();
  appRouter(tester).push(AppRoutes.rolePlayRoles);
  await tester.pumpAndSettle();
  return app;
}

void main() {
  testWidgets('a role shows its basis, powers, limits and its own scenarios', (
    tester,
  ) async {
    await _open(tester, [_role()]);
    expect(find.text('1 powers · 1 limits'), findsOneWidget);

    await tester.tap(find.text('Fixture office'));
    await tester.pumpAndSettle();

    expect(find.text('Fixture basis, Article 75.'), findsOneWidget);
    expect(find.text('Fixture power'), findsOneWidget);
    expect(find.text('Article 74'), findsOneWidget);
    expect(find.text('Fixture limit'), findsOneWidget);
    await tester.scrollUntilVisible(find.text('Practise this role'), 200);
    expect(find.text('Scenario for Fixture office'), findsOneWidget);
    expect(find.text('Scenario for Another office'), findsNothing);
  });

  testWidgets('a role with no listed powers says so, never guesses', (
    tester,
  ) async {
    await _open(tester, [_role(powers: [])]);
    await tester.tap(find.text('Fixture office'));
    await tester.pumpAndSettle();
    expect(find.text('None listed in the reviewed record.'), findsOneWidget);
  });

  testWidgets('no verified roles is an honest empty state', (tester) async {
    await _open(tester, []);
    expect(find.text('No roles yet'), findsOneWidget);
  });

  testWidgets('a malformed role is never shown', (tester) async {
    final broken = _role()..remove('limitations');
    await _open(tester, [broken]);
    expect(find.text('Fixture office'), findsNothing);
  });

  testWidgets(
    'a profiled role shows the four "Understand your role" sections',
    (tester) async {
      Map<String, Object?> item(
        String title,
        String kind,
        String holder, [
        String? requires,
      ]) => {
        'title': title,
        'description': '$title description.',
        'article_refs': ['75'],
        'citation_chunk_id': null,
        'kind': kind,
        'holder': holder,
        'requires': requires,
      };
      await _open(tester, [
        {
          ..._role(),
          'powers': [
            item('Fixture power', 'power', 'individual_office'),
            item('Fixture holder summary', 'who_holds', 'council_of_ministers'),
          ],
          'limitations': [
            item('Fixture prohibited', 'prohibited', 'constitution'),
            item(
              'Fixture approval',
              'requires_approval',
              'president',
              'the President',
            ),
          ],
        },
      ]);
      await tester.tap(find.text('Fixture office'));
      await tester.pumpAndSettle();

      for (final heading in [
        'Understand your role',
        'Powers and responsibilities',
        'Limits and prohibited actions',
        'Needs another authority, approval or procedure',
        'The office or the institution?',
      ]) {
        await tester.scrollUntilVisible(
          find.text(heading),
          150,
          scrollable: find.byType(Scrollable).first,
        );
        expect(find.text(heading), findsOneWidget);
      }
      expect(find.text('Requires: the President'), findsOneWidget);
      expect(find.text('Council of Ministers (collective)'), findsOneWidget);
    },
  );
}
