// The Articles repository over the API — section 9.8 (REQ-API-013), section
// 36.3 (success, empty, 4xx, 5xx, timeout, offline), REQ-FE-010; ADR 0012
// (D-M1); ADR 0007 (not found cannot be retried).
//
// Every call goes through the app's own client over a scripted adapter, so
// the bearer and the error mapping under test are the real ones. Every body
// is synthetic (REQ-AGT-003).

import 'dart:async';

import 'package:constitutionx/core/errors/app_error.dart';
import 'package:constitutionx/core/network/api_client.dart';
import 'package:constitutionx/features/articles/data/articles_remote_data_source.dart';
import 'package:constitutionx/features/articles/data/remote_article_repository.dart';
import 'package:constitutionx/features/articles/domain/article_repository.dart';
import 'package:dio/dio.dart';
import 'package:flutter_test/flutter_test.dart';

import '../../../support/fake_api_adapter.dart';
import '../../../support/fake_auth_app.dart';

const _id = 'fixture-id-1';
const _text = "Fixture _text_ [^1] with ''quotes''.\n---\n[^1]: Fixture note.";

Map<String, Object?> _item(String number) => {
  'id': 'fixture-$number',
  'number': number,
  'part': 'III',
  'chapter': null,
  'title': 'Fixture $number',
  'verification_status': 'verified',
  'reviewed_at': '2026-10-04T09:54:03Z',
  'source_id': 'fixture-source',
};

Map<String, Object?> _page(List<String> numbers, {required bool hasNext}) => {
  'data': [for (final n in numbers) _item(n)],
  'meta': {
    'page': 1,
    'page_size': 20,
    'total': numbers.length + (hasNext ? 1 : 0),
    'has_next': hasNext,
  },
};

Map<String, Object?> get _detail => {
  'data': {
    ..._item('12X'),
    'id': _id,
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
  },
  'meta': <String, Object?>{},
};

/// The repository over a signed-in app's real client.
Future<(ArticleRepository, FakeApiAdapter)> _repository() async {
  final app = await FakeAuthApp.start();
  final dio = app.container().read(apiClientProvider);
  return (RemoteArticleRepository(ArticlesRemoteDataSource(dio)), app.api);
}

Never _timeout(RequestOptions request) => throw DioException(
  requestOptions: request,
  type: DioExceptionType.receiveTimeout,
);

Future<AppError> _failure(Future<Object?> call) async {
  try {
    await call;
  } on AppError catch (error) {
    return error;
  }
  fail('expected an AppError');
}

void main() {
  test('a page is requested with its bounds and the bearer, and keeps the '
      "server's has_next", () async {
    final (repository, api) = await _repository();
    api.on(
      'GET',
      articlesPath,
      (_) => json(200, _page(['12', '13'], hasNext: true)),
    );

    final page = await repository.fetchArticles(page: 2, pageSize: 2);

    final request = api.requests.single;
    expect(request.queryParameters, {'page': 2, 'page_size': 2});
    expect(request.headers['Authorization'], startsWith('Bearer '));
    expect([for (final item in page.items) item.number], ['12', '13']);
    expect(page.hasNext, isTrue);
  });

  test('the default page is the first, 20 long (section 30.1)', () async {
    final (repository, api) = await _repository();
    api.on('GET', articlesPath, (_) => json(200, _page([], hasNext: false)));

    final page = await repository.fetchArticles();

    expect(api.requests.single.queryParameters, {'page': 1, 'page_size': 20});
    expect(page.items, isEmpty);
    expect(page.hasNext, isFalse);
  });

  test('a detail is requested by id and keeps its text and source', () async {
    final (repository, api) = await _repository();
    api.on('GET', '$articlesPath/$_id', (_) => json(200, _detail));

    final detail = await repository.fetchArticle(_id);

    expect(api.requests.single.headers['Authorization'], startsWith('Bearer '));
    expect(detail.officialText, _text);
    expect(detail.source.document, 'Fixture document');
  });

  test('an id is sent as one path segment, whatever it holds', () async {
    final (repository, api) = await _repository();
    api.on('GET', '$articlesPath/a%2Fb%3Fc', (_) => json(200, _detail));

    await expectLater(repository.fetchArticle('a/b?c'), completes);
    expect(api.count('GET', '$articlesPath/a%2Fb%3Fc'), 1);
  });

  test('a missing Article is not found, and no retry can fix it '
      '(ADR 0007)', () async {
    final (repository, api) = await _repository();
    api.on(
      'GET',
      '$articlesPath/$_id',
      (_) => json(404, envelope('ARTICLE_NOT_FOUND')),
    );

    final error = await _failure(repository.fetchArticle(_id));

    expect(error.code, AppErrorCode.notFound);
    expect(error.isRetryable, isFalse);
  });

  group(
    'every failure leaves as the catalog error the shared mapper gives',
    () {
      final cases = <(String, FakeRoute, AppErrorCode)>[
        (
          '429',
          (_) => json(429, envelope('RATE_LIMITED')),
          AppErrorCode.rateLimited,
        ),
        (
          '503',
          (_) => json(503, envelope('UPSTREAM_UNAVAILABLE')),
          AppErrorCode.upstreamUnavailable,
        ),
        (
          '500',
          (_) => json(500, envelope('INTERNAL_ERROR')),
          AppErrorCode.internal,
        ),
        (
          '400',
          (_) => json(400, envelope('VALIDATION_FAILED')),
          AppErrorCode.validationFailed,
        ),
        ('timeout', _timeout, AppErrorCode.upstreamUnavailable),
        ('offline', offline, AppErrorCode.offline),
      ];
      for (final (name, route, code) in cases) {
        test('list: $name', () async {
          final (repository, api) = await _repository();
          api.on('GET', articlesPath, route);
          expect((await _failure(repository.fetchArticles())).code, code);
        });
        test('detail: $name', () async {
          final (repository, api) = await _repository();
          api.on('GET', '$articlesPath/$_id', route);
          expect((await _failure(repository.fetchArticle(_id))).code, code);
        });
      }
    },
  );

  group('a 200 that breaks the contract is internal: nothing malformed is '
      'shown', () {
    final bodies = <String, Object?>{
      'not an object': ['fixture'],
      'no meta': {'data': <Object?>[]},
      'a bad item': {
        'data': [
          {..._item('12'), 'verification_status': 'fixture'},
        ],
        'meta': {'page': 1, 'page_size': 20, 'total': 1, 'has_next': false},
      },
      'an empty body': null,
    };
    for (final MapEntry(key: name, value: body) in bodies.entries) {
      test('list: $name', () async {
        final (repository, api) = await _repository();
        api.on('GET', articlesPath, (_) => json(200, body));
        expect(
          (await _failure(repository.fetchArticles())).code,
          AppErrorCode.internal,
        );
      });
    }

    test('detail: a source that does not match its source_id', () async {
      final (repository, api) = await _repository();
      final body = _detail;
      (body['data']! as Map<String, Object?>)['source_id'] = 'fixture-other';
      api.on('GET', '$articlesPath/$_id', (_) => json(200, body));

      expect(
        (await _failure(repository.fetchArticle(_id))).code,
        AppErrorCode.internal,
      );
    });
  });

  test('a cancelled request is not an error to show (REQ-FE-010)', () async {
    final (repository, api) = await _repository();
    final held = Completer<ResponseBody>();
    api.on('GET', articlesPath, (_) => held.future);
    final cancel = CancelToken();
    final arrived = api.arrival('GET', articlesPath);

    final call = repository.fetchArticles(cancelToken: cancel);
    await arrived;
    cancel.cancel();

    await expectLater(call, throwsA(isA<ArticleRequestCancelled>()));
  });
}
