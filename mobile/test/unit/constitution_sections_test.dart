// The hub's section cards count from records, keep the official hierarchy and
// search identifiers exactly — ADR 0019.

import 'package:constitutionx/features/constitution/domain/constitution.dart';
import 'package:constitutionx/features/constitution/presentation/constitution_sections.dart';
import 'package:flutter_test/flutter_test.dart';

OutlineItem _item(
  ItemKind kind,
  String ident, {
  int depth = 1,
  String? title,
  bool omitted = false,
}) => OutlineItem(
  crumb: Crumb(
    kind: kind,
    id: 'id-$ident',
    key: '${kind.wire}:$ident',
    ident: ident,
    number: kind == ItemKind.article ? ident : null,
    title: title,
  ),
  legalStatus: omitted ? 'omitted' : 'text_printed',
  depth: depth,
  hasText: !omitted,
  hasExplanation: false,
);

Outline _outline(List<OutlineItem> items) =>
    Outline(edition: null, items: items);

void main() {
  test('Part I counts four Articles with text and one omitted', () {
    final outline = _outline([
      _item(ItemKind.preamble, 'Preamble', depth: 0),
      _item(
        ItemKind.part,
        'Part I',
        depth: 0,
        title: 'THE UNION AND ITS TERRITORY',
      ),
      _item(ItemKind.article, '1'),
      _item(ItemKind.article, '2'),
      _item(ItemKind.article, '2A', omitted: true),
      _item(ItemKind.article, '3'),
      _item(ItemKind.article, '4'),
    ]);
    final [part] = sectionEntries(outline, ConstitutionSection.parts);
    expect(part.badge, 'I');
    expect(part.label, 'Part I');
    expect(part.contents, '4 Articles, 1 omitted · Articles 1-4');
  });

  test('Chapters and subheadings are counted as what they are, under their '
      'own Part', () {
    final outline = _outline([
      _item(ItemKind.part, 'Part XVII', depth: 0, title: 'OFFICIAL LANGUAGE'),
      _item(ItemKind.chapter, 'Chapter I'),
      _item(ItemKind.article, '343', depth: 2),
      _item(ItemKind.chapter, 'Chapter II'),
      _item(ItemKind.article, '345', depth: 2),
      _item(ItemKind.part, 'Part III', depth: 0, title: 'FUNDAMENTAL RIGHTS'),
      _item(ItemKind.subheading, 'General'),
      _item(ItemKind.article, '12', depth: 2),
    ]);
    final entries = sectionEntries(outline, ConstitutionSection.parts);
    expect(entries.map((e) => e.label), ['Part XVII', 'Part III']);
    expect(entries[0].contents, '2 Chapters · 2 Articles · Articles 343-345');
    expect(entries[1].contents, '1 heading · 1 Article · Article 12');
  });

  test('a Schedule shows its Roman number and its parts, never more '
      '"Schedules"', () {
    final outline = _outline([
      _item(ItemKind.schedule, 'Sixth Schedule', depth: 0),
      _item(ItemKind.schedulePart, 'Part I'),
      _item(ItemKind.schedulePart, 'Part II'),
    ]);
    final [schedule] = sectionEntries(outline, ConstitutionSection.schedules);
    expect(schedule.badge, 'VI');
    expect(schedule.label, 'Schedule VI');
    expect(schedule.contents, '2 parts');
    expect(schedule.contents, isNot(contains('Schedule')));
  });

  test('search matches an Article number exactly: 21 is not 21A', () {
    final outline = _outline([
      _item(ItemKind.part, 'Part III', depth: 0, title: 'FUNDAMENTAL RIGHTS'),
      _item(ItemKind.article, '21A'),
      _item(ItemKind.part, 'Part IV', depth: 0, title: 'DIRECTIVE PRINCIPLES'),
      _item(ItemKind.article, '21'),
    ]);
    final entries = sectionEntries(outline, ConstitutionSection.parts);
    expect(entries.where((e) => e.matches('21')).map((e) => e.label), [
      'Part IV',
    ]);
    expect(entries.where((e) => e.matches('Article 21A')).map((e) => e.label), [
      'Part III',
    ]);
    expect(
      entries.where((e) => e.matches('directive')).single.label,
      'Part IV',
    );
  });

  test('Amendment Acts have no outline section of their own', () {
    expect(ConstitutionSection.amendments.kind, isNull);
    expect(
      sectionEntries(_outline([]), ConstitutionSection.amendments),
      isEmpty,
    );
  });
}
