// The Articles wire contract — section 9.8 (REQ-API-013), section 11, section
// 12; ADR 0012 (A3, D-M1).
//
// Every body here is synthetic: fixture strings, never constitutional
// wording (REQ-AGT-003). The official-text fixture carries every character
// class the REQ-CNT-010 form uses, so its exact preservation is proven.

import 'package:constitutionx/features/articles/data/articles_dtos.dart';
import 'package:constitutionx/features/articles/domain/article_summary.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:json_annotation/json_annotation.dart';

/// Italics, a marker, two apostrophes, a misprint-like word, a line break and
/// the notes separator — reproduced exactly, never normalised.
const _text =
    "[^1][12X. Fixture heading.—A _fixture_ clause with ''quotes'' as "
    'printed, Dehlii unchanged.]\n(2) Fixture second paragraph.\n---\n'
    '[^1]: Fixture note, _ibid._ (w.e.f. 1-1-2000).';

Map<String, dynamic> _item({Map<String, dynamic> with_ = const {}}) => {
  'id': 'fixture-id-1',
  'number': '12X',
  'part': 'III',
  'chapter': null,
  'title': 'Fixture heading',
  'verification_status': 'verified',
  'reviewed_at': '2026-10-04T09:54:03Z',
  'source_id': 'fixture-source',
  ...with_,
};

Map<String, dynamic> _page({
  List<Object?>? data,
  Map<String, dynamic>? meta,
}) => {
  'data': data ?? [_item()],
  'meta': meta ?? {'page': 1, 'page_size': 20, 'total': 1, 'has_next': false},
};

Map<String, dynamic> _detail({Map<String, dynamic> with_ = const {}}) => {
  'data': {
    ..._item(),
    'official_text': _text,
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
    ...with_,
  },
  'meta': <String, dynamic>{},
};

Matcher get _decodingFailure => anyOf(
  isA<FormatException>(),
  isA<CheckedFromJsonException>(),
  isA<BadKeyException>(),
);

void main() {
  group('a page', () {
    test('maps to the domain with the server\'s own has_next', () {
      final page = ArticlesPageDto.fromJson(
        _page(meta: {'page': 2, 'page_size': 1, 'total': 3, 'has_next': true}),
      ).toDomain();

      expect(
        (page.page, page.pageSize, page.total, page.hasNext),
        (2, 1, 3, true),
      );
      final item = page.items.single;
      expect(item.id, 'fixture-id-1');
      expect(item.number, '12X');
      expect(item.title, 'Fixture heading');
      expect(item.part, 'III');
      expect(item.verificationStatus, VerificationStatus.verified);
      expect(item.displayReference, 'Article 12X');
    });

    test('an empty page is still a page', () {
      final page = ArticlesPageDto.fromJson(
        _page(
          data: [],
          meta: {'page': 1, 'page_size': 20, 'total': 0, 'has_next': false},
        ),
      ).toDomain();

      expect(page.items, isEmpty);
      expect((page.total, page.hasNext), (0, false));
    });

    test('every verification status maps to its domain state', () {
      const statuses = {
        'draft': VerificationStatus.draft,
        'in_review': VerificationStatus.inReview,
        'verified': VerificationStatus.verified,
        'rejected': VerificationStatus.rejected,
        'superseded': VerificationStatus.superseded,
        'retired': VerificationStatus.retired,
      };
      for (final MapEntry(key: wire, value: state) in statuses.entries) {
        final item = ArticleListItemDto.fromJson(
          _item(with_: {'verification_status': wire}),
        ).toDomain();
        expect(item.verificationStatus, state, reason: wire);
      }
    });

    test('a key the contract does not define is ignored', () {
      final item = ArticleListItemDto.fromJson(
        _item(with_: {'added_later': 'fixture'}),
      ).toDomain();

      expect(item.number, '12X');
    });
  });

  group('a list item that breaks the contract is refused', () {
    final cases = <String, Map<String, dynamic>>{
      'missing key': {..._item()}..remove('source_id'),
      'missing nullable key': {..._item()}..remove('chapter'),
      'wrong type': _item(with_: {'number': 12}),
      'null required value': _item(with_: {'id': null}),
      'unknown status': _item(with_: {'verification_status': 'approved'}),
      'local timestamp': _item(with_: {'reviewed_at': '2026-10-04T09:54:03'}),
      'fractional timestamp': _item(
        with_: {'reviewed_at': '2026-10-04T09:54:03.5Z'},
      ),
      'no title': _item(with_: {'title': null}),
    };
    for (final MapEntry(key: name, value: body) in cases.entries) {
      test(name, () {
        expect(
          () => ArticleListItemDto.fromJson(body).toDomain(),
          throwsA(_decodingFailure),
        );
      });
    }

    test('a page whose meta breaks the contract', () {
      expect(
        () => ArticlesPageDto.fromJson(
          _page(meta: {'page': 1, 'page_size': 20, 'total': 1}),
        ),
        throwsA(_decodingFailure),
      );
      expect(
        () => ArticlesPageDto.fromJson(
          _page(
            meta: {'page': 1, 'page_size': 20, 'total': 1, 'has_next': 'false'},
          ),
        ),
        throwsA(_decodingFailure),
      );
    });
  });

  group('a detail', () {
    test('keeps the official text exactly as received', () {
      final detail = ArticleDetailEnvelopeDto.fromJson(
        _detail(),
      ).data.toDomain();

      expect(detail.officialText, _text);
      expect(detail.officialText!.codeUnits, _text.codeUnits);
    });

    test('maps every field and the source provenance', () {
      final detail = ArticleDetailEnvelopeDto.fromJson(
        _detail(
          with_: {
            'key_points': {
              'points': [
                {'text': 'Fixture point.', 'citation_chunk_id': null},
              ],
            },
            'supersedes_id': 'fixture-older',
          },
        ),
      ).data.toDomain();

      expect(detail.id, 'fixture-id-1');
      expect(detail.number, '12X');
      expect(detail.title, 'Fixture heading');
      expect(detail.part, 'III');
      expect(detail.chapter, isNull);
      expect(detail.verificationStatus, VerificationStatus.verified);
      expect(detail.reviewedAt, DateTime.utc(2026, 10, 4, 9, 54, 3));
      expect(detail.createdAt, DateTime.utc(2026, 10, 4, 9));
      expect(detail.updatedAt, DateTime.utc(2026, 10, 4, 9, 54, 3));
      expect(detail.simplifiedExplanation, isNull);
      expect(detail.keyPoints!.single.text, 'Fixture point.');
      expect(detail.keyPoints!.single.citationChunkId, isNull);
      expect(detail.supersedesId, 'fixture-older');
      expect(detail.supersededById, isNull);
      expect(detail.displayReference, 'Article 12X');
      final source = detail.source;
      expect(source.id, 'fixture-source');
      expect(source.authority, 'Fixture authority');
      expect(source.document, 'Fixture document');
      expect(source.sourceType, 'constitution');
      expect(source.version, '2026-05-01');
      expect(source.effectiveDate, DateTime.utc(2026, 5, 1));
    });

    test('absent optional values stay absent', () {
      final detail = ArticleDetailEnvelopeDto.fromJson(
        _detail(
          with_: {
            'reviewed_at': null,
            'official_text': null,
            'source': {
              'id': 'fixture-source',
              'authority': 'Fixture authority',
              'document': 'Fixture document',
              'source_type': null,
              'version': 'fixture-1',
              'effective_date': null,
            },
          },
        ),
      ).data.toDomain();

      expect(detail.reviewedAt, isNull);
      expect(detail.officialText, isNull);
      expect(detail.keyPoints, isNull);
      expect(detail.source.sourceType, isNull);
      expect(detail.source.effectiveDate, isNull);
    });
  });

  group('a detail that breaks the contract is refused', () {
    final cases = <String, Map<String, dynamic>>{
      'source_id not naming its source': {'source_id': 'fixture-other'},
      'missing source': {'source': null},
      'bad effective date': {
        'source': {
          'id': 'fixture-source',
          'authority': 'Fixture authority',
          'document': 'Fixture document',
          'source_type': null,
          'version': 'fixture-1',
          'effective_date': '01-05-2026',
        },
      },
      'bad created_at': {'created_at': 'yesterday'},
      'key points without points': {
        'key_points': <String, Object?>{'items': <Object?>[]},
      },
      'no title': {'title': null},
    };
    for (final MapEntry(key: name, value: change) in cases.entries) {
      test(name, () {
        expect(
          () => ArticleDetailEnvelopeDto.fromJson(
            _detail(with_: change),
          ).data.toDomain(),
          throwsA(_decodingFailure),
        );
      });
    }

    test('an envelope without data', () {
      expect(
        () => ArticleDetailEnvelopeDto.fromJson({'meta': <String, dynamic>{}}),
        throwsA(_decodingFailure),
      );
    });
  });
}
