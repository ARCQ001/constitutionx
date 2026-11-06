// The app over a scripted whole-Constitution API — ADR 0019.
//
// A small corpus in the server's shape: the Preamble, Part III with a
// sub-heading and Articles 21 and 21A (21A explained, 21 not), an omitted
// Article 238 with its source evidence, Part V with a Chapter, and the Tenth
// Schedule. Every text is a visible fixture (REQ-AGT-003): no provision is
// retyped here.

import 'package:dio/dio.dart';

import 'fake_api_adapter.dart';

const editionJson = {
  'source_id': 'source-1',
  'authority': 'Fixture authority',
  'document': 'The Constitution of India',
  'version': '2026-05-01',
  'effective_date': '2026-05-01',
  'checksum': 'sha256:fixture',
};

Map<String, Object?> crumb(
  String kind,
  String id,
  String key,
  String ident, {
  String? number,
  String? title,
}) => {
  'kind': kind,
  'id': id,
  'key': key,
  'ident': ident,
  'number': number,
  'title': title,
};

Map<String, Object?> item(
  String kind,
  String id,
  String key,
  String ident,
  int depth, {
  String? number,
  String? title,
  String legal = 'text_printed',
  bool text = true,
  bool explained = false,
}) => {
  ...crumb(kind, id, key, ident, number: number, title: title),
  'legal_status': legal,
  'depth': depth,
  'has_text': text,
  'has_explanation': explained,
};

final outlineJson = {
  'edition': editionJson,
  'items': [
    item('preamble', 'u-pre', 'preamble', 'Preamble', 0, title: 'Preamble'),
    item(
      'part',
      'u-3',
      'part:III',
      'Part III',
      0,
      title: 'FIXTURE RIGHTS',
      text: false,
    ),
    item(
      'subheading',
      'u-sh',
      'subheading:III//x',
      'III//Fixture group',
      1,
      title: 'Fixture group',
      text: false,
    ),
    item(
      'article',
      'a-21',
      'article:21',
      '21',
      2,
      number: '21',
      title: 'Fixture twenty-one',
    ),
    item(
      'article',
      'a-21a',
      'article:21A',
      '21A',
      2,
      number: '21A',
      title: 'Fixture twenty-one A',
      explained: true,
    ),
    item(
      'part',
      'u-7',
      'part:VII',
      'Part VII',
      0,
      title: 'FIXTURE OMITTED PART',
      legal: 'omitted',
      text: false,
    ),
    item(
      'article',
      'a-238',
      'article:238',
      '238',
      1,
      number: '238',
      title: 'Omitted.',
      legal: 'omitted',
      text: false,
    ),
    item(
      'schedule',
      'u-10',
      'schedule:tenth',
      'Tenth Schedule',
      0,
      title: 'Fixture schedule',
    ),
  ],
};

const pagesNone = {
  'pdf': [42, 42],
  'printed_on_page': <String, int>{},
};
const pagesPrinted = {
  'pdf': [52, 53],
  'printed_on_page': {'52': 21},
};

Map<String, Object?> notes({
  String? evidence,
  List<String> visual = const [],
}) => {
  'omitted_headings': <Object?>[],
  'unanchored_notes': <Object?>[],
  'orphan_markers': <Object?>[],
  'omission_evidence': evidence == null
      ? null
      : {'contents_pdf_page': 17, 'note_in': 'part:VII', 'note': evidence},
  'visual_check': visual,
};

const sourceJson = {
  'id': 'source-1',
  'authority': 'Fixture authority',
  'document': 'The Constitution of India',
  'source_type': 'constitution',
  'version': '2026-05-01',
  'effective_date': '2026-05-01',
};

Map<String, Object?> reading(
  String id,
  String number,
  String title,
  String? text, {
  List<int>? indents,
  Map<String, Object?>? previous,
  Map<String, Object?>? next,
  bool explained = false,
  String legal = 'text_printed',
  Map<String, Object?> pages = pagesNone,
  Map<String, Object?>? sourceNotes,
}) => {
  'id': id,
  'number': number,
  'title': title,
  'contents_title': '$title.',
  'body_title': '$title.',
  'part': 'III',
  'chapter': null,
  'legal_status': legal,
  'official_text': text,
  'layout': 'paragraphs',
  'indents': indents,
  'source_pages': pages,
  'notes': sourceNotes ?? notes(),
  'location': [
    crumb('part', 'u-3', 'part:III', 'Part III', title: 'FIXTURE RIGHTS'),
  ],
  'previous': previous,
  'next': next,
  'related': [
    {
      'target': crumb(
        'schedule',
        'u-10',
        'schedule:tenth',
        'Tenth Schedule',
        title: 'Fixture schedule',
      ),
      'reason': 'mentioned_in_text',
    },
  ],
  'has_explanation': explained,
  'verification_status': 'verified',
  'reviewed_at': '2026-10-04T09:54:03Z',
  'source': sourceJson,
};

const text21 =
    '21. Fixture twenty-one.—(1) Fixture clause one\n(a) fixture item[^1]\n---\n'
    '[^1]: Fixture note printed in the source.';
const text21A =
    '21A. Fixture twenty-one A.—Fixture text of 21A[^1].\n---\n'
    '[^1]: [Editorial: the source prints this marker but no note for it on PDF page 42.]';

final readings = {
  'a-21': reading(
    'a-21',
    '21',
    'Fixture twenty-one',
    text21,
    indents: [0, 1],
    next: crumb(
      'article',
      'a-21a',
      'article:21A',
      '21A',
      number: '21A',
      title: 'Fixture twenty-one A',
    ),
    pages: pagesPrinted,
  ),
  'a-21a': reading(
    'a-21a',
    '21A',
    'Fixture twenty-one A',
    text21A,
    indents: [0],
    explained: true,
    previous: crumb(
      'article',
      'a-21',
      'article:21',
      '21',
      number: '21',
      title: 'Fixture twenty-one',
    ),
  ),
  'a-238': reading(
    'a-238',
    '238',
    'Omitted.',
    null,
    legal: 'omitted',
    sourceNotes: notes(evidence: 'Fixture omission note (w.e.f. 1-11-1956)'),
  ),
};

Map<String, Object?> unit(
  String id,
  String kind,
  String key,
  String ident,
  String title, {
  String? text,
  List<Map<String, Object?>> children = const [],
}) => {
  'id': id,
  'key': key,
  'kind': kind,
  'ident': ident,
  'title': title,
  'contents_title': title,
  'legal_status': 'text_printed',
  'official_text': text,
  'layout': 'paragraphs',
  'indents': text == null ? null : [0],
  'source_pages': pagesNone,
  'notes': notes(),
  'location': <Object?>[],
  'children': children,
  'previous': null,
  'next': null,
  'edition': editionJson,
};

final units = {
  'u-pre': unit(
    'u-pre',
    'preamble',
    'preamble',
    'Preamble',
    'Preamble',
    text: 'WE, THE FIXTURE PEOPLE, fixture words.',
  ),
  'u-3': unit(
    'u-3',
    'part',
    'part:III',
    'Part III',
    'FIXTURE RIGHTS',
    children: [
      crumb(
        'subheading',
        'u-sh',
        'subheading:III//x',
        'III//Fixture group',
        title: 'Fixture group',
      ),
      crumb(
        'article',
        'a-21',
        'article:21',
        '21',
        number: '21',
        title: 'Fixture twenty-one',
      ),
      crumb(
        'article',
        'a-21a',
        'article:21A',
        '21A',
        number: '21A',
        title: 'Fixture twenty-one A',
      ),
    ],
  ),
  'u-10': unit(
    'u-10',
    'schedule',
    'schedule:tenth',
    'Tenth Schedule',
    'Fixture schedule',
    text: '1. Fixture paragraph of the schedule.',
  ),
};

const explanation21A = {
  'article_id': 'a-21a',
  'language': 'en',
  'version': 1,
  'body': {
    'goal': 'Fixture goal.',
    'explanation': 'Fixture plain explanation.',
    'who': ['Fixture person'],
    'conditions': ['Fixture condition'],
    'example': 'Fixture hypothetical example.',
    'connections': [
      {'ref': 'article:21', 'why': 'Fixture reason.'},
    ],
    'recap': 'Fixture recap.',
  },
  'verification_status': 'verified',
  'reviewed_at': '2026-10-26T10:00:00Z',
};

Map<String, Object?> ok(Object? data) => {'data': data};

/// Scripts every Constitution route on [api].
void scriptConstitution(FakeApiAdapter api) {
  api.on('GET', '/constitution', (_) => json(200, ok(outlineJson)));
  for (final entry in readings.entries) {
    api.on(
      'GET',
      '/constitution/articles/${entry.key}',
      (_) => json(200, ok(entry.value)),
    );
  }
  for (final entry in units.entries) {
    api.on(
      'GET',
      '/constitution/units/${entry.key}',
      (_) => json(200, ok(entry.value)),
    );
  }
  api.on(
    'GET',
    '/constitution/articles/a-21a/explanation',
    (_) => json(200, ok(explanation21A)),
  );
  api.on('GET', '/constitution/search', (RequestOptions request) {
    final q = request.queryParameters['q'];
    final hits = q == '21'
        ? [
            {
              'target': crumb(
                'article',
                'a-21',
                'article:21',
                '21',
                number: '21',
                title: 'Fixture twenty-one',
              ),
              'match': 'number',
              'snippet': null,
            },
            {
              'target': crumb(
                'article',
                'a-21a',
                'article:21A',
                '21A',
                number: '21A',
                title: 'Fixture twenty-one A',
              ),
              'match': 'number_variant',
              'snippet': null,
            },
          ]
        : <Object?>[];
    return json(200, ok({'query': q, 'hits': hits}));
  });
  api.on('GET', '/bookmarks', (_) => json(200, ok(<Object?>[])));
  api.on(
    'GET',
    '/constitution/offline',
    (_) => json(
      200,
      ok({
        'outline': outlineJson,
        'articles': readings.values.toList(),
        'units': units.values.toList(),
        'explanations': [explanation21A],
      }),
    ),
  );
}
