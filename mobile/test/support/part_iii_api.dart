// The app over a scripted API that serves the committed Part III records.
//
// `GET /articles` pages the 30 records in file order, 20 to a page, with the
// server's has_next; `GET /articles/fixture-<number>` answers that record's
// detail. Number, title, official text and the omitted flag come from the
// committed extraction (part_iii_texts.dart); ids, timestamps and the source
// block are fixtures. Nothing constitutional is retyped here (REQ-AGT-003).
//
// Also the small steps the end-to-end tests share: starting the app, signing
// in, the router, and pumping a bounded number of frames while a skeleton's
// shimmer keeps `pumpAndSettle` from ever settling.

import 'package:constitutionx/core/cache/app_database.dart';
import 'package:constitutionx/features/articles/data/articles_remote_data_source.dart';
import 'package:constitutionx/features/articles/presentation/articles_screen.dart';
import 'package:constitutionx/shared/components/app_button.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:go_router/go_router.dart';

import 'fake_api_adapter.dart';
import 'fake_auth_app.dart';
import 'part_iii_texts.dart';

const _pageSize = 20;

/// The fixture id the scripted API gives Article [number].
String partIIIId(String number) => 'fixture-$number';

/// The detail path of Article [number].
String partIIIPath(String number) => '$articlesPath/${partIIIId(number)}';

Map<String, Object?> _item(String number) => {
  'id': partIIIId(number),
  'number': number,
  'part': 'III',
  'chapter': null,
  'title': partIIITitles[number],
  'verification_status': 'verified',
  'reviewed_at': '2026-10-04T09:54:03Z',
  'source_id': 'fixture-source',
};

/// Page [page] of the committed records, as the server pages them.
Map<String, Object?> partIIIPage(int page) {
  final numbers = partIIITexts.keys.toList();
  final start = (page - 1) * _pageSize;
  final end = (start + _pageSize).clamp(0, numbers.length);
  return {
    'data': [
      for (final number in numbers.sublist(start.clamp(0, end), end))
        _item(number),
    ],
    'meta': {
      'page': page,
      'page_size': _pageSize,
      'total': numbers.length,
      'has_next': end < numbers.length,
    },
  };
}

/// Article [number]'s detail, its official text exactly as committed.
Map<String, Object?> partIIIDetail(String number) => {
  'data': {
    ..._item(number),
    'official_text': partIIITexts[number],
    'simplified_explanation': null,
    'key_points': null,
    'supersedes_id': null,
    'superseded_by_id': null,
    'created_at': '2026-10-04T09:00:00Z',
    'updated_at': '2026-10-04T09:54:03Z',
    'source': {
      'id': 'fixture-source',
      'authority': 'Fixture authority',
      'document': 'Fixture document',
      'source_type': 'constitution',
      'version': '2026-05-01',
      'effective_date': '2026-05-01',
    },
  },
  'meta': <String, Object?>{},
};

/// Answers the list by page and every committed Article's detail. A test
/// scripts a route again to answer it differently.
void scriptPartIII(FakeApiAdapter api) {
  api.on(
    'GET',
    articlesPath,
    (request) => json(200, partIIIPage(request.queryParameters['page'] as int)),
  );
  for (final number in partIIITexts.keys) {
    api.on('GET', partIIIPath(number), (_) => json(200, partIIIDetail(number)));
  }
}

/// The app over the Part III API, pumped until its first screen settles.
/// [script] runs after the Part III routes, to answer some differently.
Future<FakeAuthApp> startPartIIIApp(
  WidgetTester tester, {
  bool signedIn = true,
  List<String>? log,
  void Function(FakeApiAdapter api)? script,
  String access = 'access-1',
  AppDatabase? database,
}) async {
  final app = await FakeAuthApp.start(
    signedIn: signedIn,
    log: log,
    access: access,
    database: database,
  );
  scriptPartIII(app.api);
  script?.call(app.api);
  await tester.pumpWidget(app.widget);
  await tester.pumpAndSettle();
  return app;
}

/// Signs in from the sign-in screen; the login route answers `a-2`/`r-2`.
Future<void> signInAsA2(WidgetTester tester, FakeApiAdapter api) async {
  api.on('POST', '/auth/login', (_) => json(200, tokenPair('a-2', 'r-2')));
  await tester.enterText(find.byType(TextField).at(0), 'a@example.test');
  await tester.enterText(find.byType(TextField).at(1), 'pw');
  await tester.tap(find.widgetWithText(AppButton, 'Sign in'));
  await tester.pumpAndSettle();
}

GoRouter appRouter(WidgetTester tester) =>
    tester.widget<MaterialApp>(find.byType(MaterialApp)).routerConfig!
        as GoRouter;

/// Pumps frames, letting Dio's zero-delay steps run, until [done] holds. The
/// cap is a guard against a hang, not an expectation.
Future<void> pumpUntil(WidgetTester tester, bool Function() done) async {
  for (var frame = 0; frame < 100 && !done(); frame++) {
    await tester.pump(const Duration(milliseconds: 16));
  }
  expect(done(), isTrue, reason: 'the expected state never arrived');
}

/// The Articles list's scroll position.
ScrollPosition listPosition(WidgetTester tester) => tester
    .state<ScrollableState>(
      find.descendant(
        of: find.byType(ArticlesScreen),
        matching: find.byType(Scrollable),
      ),
    )
    .position;
