// Constitution Amendment Acts in Learn (migration 0014, proposed): the list, a
// number-first search, and an Act's reader keeping the enacted sections and the
// Statement of Objects and Reasons apart. Every text is a visible fixture: no
// Act is retyped here.

import 'package:constitutionx/core/routing/app_router.dart';
import 'package:dio/dio.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

import '../support/constitution_api.dart';
import '../support/fake_api_adapter.dart';
import '../support/fake_auth_app.dart';
import '../support/learn_api.dart';
import '../support/part_iii_api.dart';

Map<String, Object?> _summary(String id, int number, int year) => {
  'id': id,
  'number': number,
  'year': year,
  'title': 'Fixture Amendment Act $number',
  'sections': 2,
};

Map<String, Object?> _detail({required bool ocr, String? objects}) => {
  'id': 'act-44',
  'number': 44,
  'year': 1978,
  'title': 'Fixture Amendment Act 44',
  'long_title': 'Fixture long title.',
  'language': 'en',
  'enacted_text': 'Fixture enacted text.',
  'text_sha256': 'a' * 64,
  'objects_and_reasons': objects,
  'assent_date': ocr ? null : '1979-04-30',
  'commencement': null,
  'source': {
    'authority': 'Fixture authority',
    'url': 'https://example.invalid/act-44.pdf',
    'file_sha256': 'b' * 64,
    'file_pages': 3,
    'text_method': ocr ? 'ocr' : 'text_layer',
  },
  'sections': [
    {
      'id': 's-1',
      'ordinal': 1,
      'number': '1',
      'heading': 'Fixture short title',
      'text': 'Fixture section one.',
      'pdf_pages': [1, 1],
      'provisions': <Object?>[],
    },
    {
      'id': 's-2',
      'ordinal': 2,
      'number': '2',
      'heading': 'Fixture amendment of article 21',
      'text': 'Fixture section two.',
      'pdf_pages': [1, 2],
      'provisions': [
        {
          'target_key': 'article:21',
          'effect': 'amended',
          'as_printed': 'Fixture words',
        },
      ],
    },
  ],
  'previous': {'id': 'act-1', 'number': 1, 'title': 'Fixture Amendment Act 1'},
  'next': null,
};

void _scriptActs(
  FakeApiAdapter api, {
  required bool ocr,
  String? objects,
  List<String>? bookmarkCalls,
}) {
  api.on(
    'GET',
    '/amendment-acts',
    (_) => json(
      200,
      ok({
        'acts': [_summary('act-1', 1, 1951), _summary('act-44', 44, 1978)],
      }),
    ),
  );
  api.on(
    'GET',
    '/amendment-acts/act-44',
    (_) => json(200, ok(_detail(ocr: ocr, objects: objects))),
  );
  api.on('GET', '/amendment-acts/search', (RequestOptions request) {
    final q = request.queryParameters['q'];
    return json(
      200,
      ok({
        'query': q,
        'hits': [
          if (q == '44')
            {
              'act': _summary('act-44', 44, 1978),
              'match': 'number',
              'section_number': null,
              'snippet': null,
            },
        ],
      }),
    );
  });
  api.on('GET', '/amendment-acts/bookmarks', (_) => json(200, ok(<Object?>[])));
  api.on('PUT', '/amendment-acts/act-44/bookmark', (_) {
    bookmarkCalls?.add('put');
    return json(
      200,
      ok({
        'act': _summary('act-44', 44, 1978),
        'created_at': '2026-10-30T00:00:00Z',
      }),
    );
  });
}

Future<FakeAuthApp> _start(
  WidgetTester tester,
  String location, {
  bool ocr = false,
  String? objects,
  List<String>? bookmarkCalls,
}) async {
  tester.view
    ..physicalSize = const Size(1080, 4000)
    ..devicePixelRatio = 2;
  addTearDown(tester.view.reset);
  final app = await FakeAuthApp.start();
  scriptPartIII(app.api);
  scriptLearn(app.api);
  scriptConstitution(app.api);
  _scriptActs(
    app.api,
    ocr: ocr,
    objects: objects,
    bookmarkCalls: bookmarkCalls,
  );
  await tester.pumpWidget(app.widget);
  await tester.pumpAndSettle();
  appRouter(tester).go(location);
  await tester.pumpAndSettle();
  return app;
}

void main() {
  testWidgets('the Amendments section lists the Acts in number order and '
      'says they are a separate collection', (tester) async {
    await _start(tester, AppRoutes.constitutionSection('amendments'));
    expect(find.text('Fixture Amendment Act 1'), findsOneWidget);
    expect(find.text('Fixture Amendment Act 44'), findsOneWidget);
    expect(find.text('1st'), findsOneWidget);
    expect(find.text('44th'), findsOneWidget);
    expect(find.textContaining('separate collection'), findsOneWidget);
    expect(
      tester.getTopLeft(find.text('Fixture Amendment Act 1')).dy,
      lessThan(tester.getTopLeft(find.text('Fixture Amendment Act 44')).dy),
    );
  });

  testWidgets('a search for an Act number shows that Act first', (
    tester,
  ) async {
    await _start(tester, AppRoutes.constitutionSection('amendments'));
    await tester.enterText(find.byType(TextField).first, '44');
    await tester.pump(const Duration(milliseconds: 400));
    await tester.pumpAndSettle();
    expect(find.text('Act number 44'), findsOneWidget);
    expect(find.text('Fixture Amendment Act 1'), findsNothing);
  });

  testWidgets('the reader keeps the sections and the Statement of Objects and '
      'Reasons apart, shows the source and bookmarks the Act', (tester) async {
    final calls = <String>[];
    await _start(
      tester,
      AppRoutes.amendmentAct('act-44'),
      objects: 'Fixture statement.',
      bookmarkCalls: calls,
    );
    expect(find.text('ENACTED SECTIONS'), findsOneWidget);
    expect(find.text('Fixture section one.'), findsOneWidget);
    expect(find.text('Fixture section two.'), findsOneWidget);
    expect(find.textContaining('Article 21 · amended'), findsOneWidget);
    expect(find.text('STATEMENT OF OBJECTS AND REASONS'), findsOneWidget);
    expect(find.textContaining('not part of the Act'), findsOneWidget);
    expect(find.text('Fixture statement.'), findsOneWidget);
    expect(
      find.textContaining('Assent as printed: 1979-04-30'),
      findsOneWidget,
    );
    expect(find.textContaining('text layer'), findsOneWidget);
    expect(find.textContaining('Previous: 1'), findsOneWidget);
    await tester.tap(find.byTooltip('Bookmark this Act'));
    await tester.pumpAndSettle();
    expect(calls, ['put']);
  });

  testWidgets('a scanned Act says its text was read from the page images and '
      'no date is invented', (tester) async {
    await _start(tester, AppRoutes.amendmentAct('act-44'), ocr: true);
    expect(find.textContaining('read from its page images'), findsOneWidget);
    expect(find.text('No date is printed in this file.'), findsOneWidget);
    expect(
      find.textContaining('prints no Statement of Objects and Reasons'),
      findsOneWidget,
    );
  });
}
