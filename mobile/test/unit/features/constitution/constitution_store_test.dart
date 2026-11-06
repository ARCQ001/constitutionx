// The Constitution's device copy and reading positions — section 31, ADR 0019.

import 'package:constitutionx/features/constitution/data/constitution_store.dart';
import 'package:constitutionx/features/constitution/domain/constitution.dart';
import 'package:flutter_test/flutter_test.dart';

import '../../../support/fake_auth_app.dart';

void main() {
  test(
    'documents are kept with their edition and read back unchanged',
    () async {
      final db = memoryDatabase();
      addTearDown(db.close);
      final store = ConstitutionStore(
        db,
        clock: () => DateTime.utc(2026, 10, 27),
      );
      await store.save('article:a-1', {'number': '21A'}, edition: '2026-05-01');
      final copy = await store.read('article:a-1');
      expect(copy!.json, {'number': '21A'});
      expect(copy.edition, '2026-05-01');
      expect(await store.countArticles(), 1);
    },
  );

  test('reading positions are per user, the latest is "Continue reading", and '
      'purging a user removes only theirs', () async {
    final db = memoryDatabase();
    addTearDown(db.close);
    var now = DateTime.utc(2026, 10, 27, 9);
    final store = ConstitutionStore(db, clock: () => now);
    await store.savePosition(
      'user-a',
      const ReadingPosition(
        itemKey: 'article:a-21',
        label: 'Article 21',
        offset: 120,
      ),
    );
    now = now.add(const Duration(minutes: 1));
    await store.savePosition(
      'user-a',
      const ReadingPosition(
        itemKey: 'article:a-21a',
        label: 'Article 21A',
        offset: 40,
      ),
    );
    await store.savePosition(
      'user-b',
      const ReadingPosition(
        itemKey: 'article:a-21',
        label: 'Article 21',
        offset: 7,
      ),
    );

    expect((await store.latest('user-a'))!.itemKey, 'article:a-21a');
    expect((await store.position('user-a', 'article:a-21'))!.offset, 120);
    expect((await store.position('user-b', 'article:a-21'))!.offset, 7);

    await db.purgeOwner('user-a');
    expect(await store.latest('user-a'), isNull);
    expect(await store.latest('user-b'), isNotNull);
  });

  test('the reader text size is remembered', () async {
    final db = memoryDatabase();
    addTearDown(db.close);
    final store = ConstitutionStore(db);
    expect(await store.textScale(), 1.0);
    await store.setTextScale(1.3);
    expect(await store.textScale(), 1.3);
  });

  test('page labels never show a calculated printed page', () {
    expect(
      SourcePages.fromJson({
        'pdf': [42, 43],
        'printed_on_page': <String, int>{},
      }).label,
      'PDF pages 42–43',
    );
    expect(
      SourcePages.fromJson({
        'pdf': [52, 52],
        'printed_on_page': {'52': 21},
      }).label,
      'PDF page 52 (printed page 21 on PDF 52)',
    );
  });
}
