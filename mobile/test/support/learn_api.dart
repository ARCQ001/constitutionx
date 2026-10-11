// The app over a scripted Learn API — ADR 0013 ("API contract").
//
// `GET /learn/modules` pages eight modules with the server's has_next, and
// `GET /learn/modules/module-<n>` answers module n's detail. The structure is
// the committed one — eight slots, each linking the Article numbers ADR 0013
// lists (27 in all; 31, 31D and 32A linked to none) — but every module title,
// topic and source string is a visible fixture: no heading is retyped here
// (REQ-AGT-003). Linked Articles reuse the Part III fixtures, so opening one
// reaches the same scripted Article detail the Articles tests read.
//
// Objective and body are null, as every committed module's are (P3), unless a
// test scripts a module differently.

import 'package:constitutionx/features/learn/data/learn_remote_data_source.dart';

import 'fake_api_adapter.dart';
import 'part_iii_api.dart';
import 'part_iii_texts.dart';

/// Slot → the Article numbers it links, as ADR 0013's relations table.
const learnLinks = <int, List<String>>{
  1: ['12', '13'],
  2: ['14', '15', '16', '17', '18'],
  3: ['19', '20', '21', '21A', '22'],
  4: ['23', '24'],
  5: ['25', '26', '27', '28'],
  6: ['29', '30'],
  7: ['31A', '31B', '31C'],
  8: ['32', '33', '34', '35'],
};

/// The fixture id of module [order].
String moduleId(int order) => 'module-$order';

/// The detail path of module [order].
String modulePath(int order) => '$learnModulesPath/${moduleId(order)}';

/// Module [order]'s fixture title. Module 7's keeps the brackets a printed
/// sub-heading can carry, so the app is seen to show them as served.
String moduleTitle(int order) =>
    order == 7 ? '[Fixture module $order]' : 'Fixture module $order';

const _source = {
  'id': 'fixture-source',
  'authority': 'Fixture authority',
  'document': 'Fixture document',
  'source_type': 'constitution',
  'version': '2026-05-01',
  'effective_date': '2026-05-01',
};

/// Module [order]'s list item.
Map<String, Object?> moduleItem(int order, {String? title}) => {
  'id': moduleId(order),
  'title': title ?? moduleTitle(order),
  'topic': 'Fixture topic',
  'order_index': order,
  'article_count': learnLinks[order]!.length,
  'verification_status': 'verified',
  'reviewed_at': '2026-10-11T09:00:00Z',
  'source_id': 'fixture-source',
};

/// One page of [orders], as the server pages them.
Map<String, Object?> modulesPage(
  List<int> orders, {
  int page = 1,
  int pageSize = 20,
  int? total,
  bool hasNext = false,
}) => {
  'data': [for (final order in orders) moduleItem(order)],
  'meta': {
    'page': page,
    'page_size': pageSize,
    'total': total ?? orders.length,
    'has_next': hasNext,
  },
};

/// A page with no module: nothing is verified yet.
const Map<String, Object?> noModulesPage = {
  'data': <Object?>[],
  'meta': {'page': 1, 'page_size': 20, 'total': 0, 'has_next': false},
};

/// Module [order]'s detail; [articles] replaces its linked Article numbers.
Map<String, Object?> moduleDetail(
  int order, {
  String? objective,
  String? body,
  List<String>? articles,
}) => {
  'data': {
    ...moduleItem(order),
    'objective': objective,
    'body': body,
    'created_at': '2026-10-11T08:00:00Z',
    'updated_at': '2026-10-11T09:00:00Z',
    'source': _source,
    'articles': [
      for (final number in articles ?? learnLinks[order]!)
        {
          'id': partIIIId(number),
          'number': number,
          'part': 'III',
          'chapter': null,
          'title': partIIITitles[number],
        },
    ],
  }..remove('article_count'),
  'meta': <String, Object?>{},
};

/// Answers the module list (all eight on one page) and every module's detail.
void scriptLearn(FakeApiAdapter api) {
  api.on(
    'GET',
    learnModulesPath,
    (_) => json(200, modulesPage([for (var o = 1; o <= 8; o++) o])),
  );
  for (final order in learnLinks.keys) {
    api.on('GET', modulePath(order), (_) => json(200, moduleDetail(order)));
  }
}
