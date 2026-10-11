// The Learn repository over the API — ADR 0013 ("API contract", A5, P3);
// section 36.3 (success, empty, 4xx, 5xx, timeout, offline, malformed);
// REQ-FE-010.
//
// Every call goes through the app's own client over a scripted adapter, so the
// bearer, the query and the error mapping under test are the real ones. Every
// body is synthetic (REQ-AGT-003).

import 'dart:async';

import 'package:constitutionx/core/errors/app_error.dart';
import 'package:constitutionx/core/network/api_client.dart';
import 'package:constitutionx/features/learn/data/learn_remote_data_source.dart';
import 'package:constitutionx/features/learn/data/remote_learn_repository.dart';
import 'package:constitutionx/features/learn/domain/learn_module.dart';
import 'package:constitutionx/features/learn/domain/learn_repository.dart';
import 'package:dio/dio.dart';
import 'package:flutter_test/flutter_test.dart';

import '../../../support/fake_api_adapter.dart';
import '../../../support/fake_auth_app.dart';
import '../../../support/learn_api.dart';

Future<(LearnRepository, FakeApiAdapter)> _repository() async {
  final app = await FakeAuthApp.start();
  final dio = app.container().read(apiClientProvider);
  return (RemoteLearnRepository(LearnRemoteDataSource(dio)), app.api);
}

Future<AppError> _failure(Future<Object?> call) async {
  try {
    await call;
  } on AppError catch (error) {
    return error;
  }
  fail('expected an AppError');
}

/// [body] with [key] replaced by [value] inside `data` (or its first item).
Map<String, Object?> _with(
  Map<String, Object?> body,
  String key,
  Object? value,
) {
  final data = body['data'];
  if (data is List) {
    final first = {...(data.first as Map<String, Object?>), key: value};
    return {
      ...body,
      'data': [first, ...data.skip(1)],
    };
  }
  return {
    ...body,
    'data': {...(data! as Map<String, Object?>), key: value},
  };
}

Map<String, Object?> _without(Map<String, Object?> body, String key) {
  final data = {...(body['data']! as Map<String, Object?>)}..remove(key);
  return {...body, 'data': data};
}

void main() {
  group('the list', () {
    test('asks for page and page_size with the bearer, and maps each item '
        'exactly as served', () async {
      final (repository, api) = await _repository();
      api.on(
        'GET',
        learnModulesPath,
        (_) =>
            json(200, modulesPage([7, 8], page: 2, total: 22, hasNext: true)),
      );

      final page = await repository.fetchModules(page: 2, pageSize: 20);

      final request = api.requests.single;
      expect(request.queryParameters, {'page': 2, 'page_size': 20});
      expect(request.headers['Authorization'], 'Bearer access-1');
      expect(
        (page.page, page.pageSize, page.total, page.hasNext),
        (2, 20, 22, true),
      );
      expect(
        page.items.first,
        const LearnModuleSummary(
          id: 'module-7',
          title: '[Fixture module 7]', // brackets kept as served (A2)
          articleCount: 3,
          verificationStatus: VerificationStatus.verified,
          topic: 'Fixture topic',
          orderIndex: 7,
        ),
      );
    });

    test('an empty page is an empty list, not an error', () async {
      final (repository, api) = await _repository();
      api.on('GET', learnModulesPath, (_) => json(200, noModulesPage));

      final page = await repository.fetchModules();

      expect(page.items, isEmpty);
      expect((page.total, page.hasNext), (0, false));
    });

    test('a null topic and position are kept null, never invented', () async {
      final (repository, api) = await _repository();
      final body = _with(
        _with(modulesPage([1]), 'topic', null),
        'order_index',
        null,
      );
      api.on('GET', learnModulesPath, (_) => json(200, body));

      final item = (await repository.fetchModules()).items.single;

      expect(
        (item.topic, item.orderIndex, item.displayPosition),
        (null, null, null),
      );
    });

    final malformed = <String, Map<String, Object?>>{
      'a missing title key': {
        'data': [
          {...moduleItem(1)}..remove('title'),
        ],
        'meta': modulesPage([1])['meta'],
      },
      'a null title': _with(modulesPage([1]), 'title', null),
      'an unknown status': _with(modulesPage([1]), 'verification_status', 'ok'),
      'a count as text': _with(modulesPage([1]), 'article_count', '3'),
      'a negative count': _with(modulesPage([1]), 'article_count', -1),
      'a local timestamp': _with(
        modulesPage([1]),
        'reviewed_at',
        '2026-10-11T09:00:00+05:30',
      ),
      'no meta': {'data': <Object?>[]},
    };
    for (final MapEntry(key: name, value: body) in malformed.entries) {
      test('$name is internal: nothing malformed is shown', () async {
        final (repository, api) = await _repository();
        api.on('GET', learnModulesPath, (_) => json(200, body));

        expect(
          await _failure(repository.fetchModules()),
          const AppError(AppErrorCode.internal),
        );
      });
    }

    test('a body that is not a JSON object is internal', () async {
      final (repository, api) = await _repository();
      api.on('GET', learnModulesPath, (_) => json(200, ['not', 'a', 'page']));

      expect(
        await _failure(repository.fetchModules()),
        const AppError(AppErrorCode.internal),
      );
    });
  });

  group('one module', () {
    test('maps the detail: source, linked Articles in served order, and a '
        'null objective and body kept null (P3)', () async {
      final (repository, api) = await _repository();
      api.on('GET', modulePath(7), (_) => json(200, moduleDetail(7)));

      final module = await repository.fetchModule('module-7');

      expect(module.title, '[Fixture module 7]');
      expect((module.objective, module.body), (null, null));
      expect(
        [for (final a in module.articles) a.number],
        ['31A', '31B', '31C'],
      );
      expect(module.articles.first.displayReference, 'Article 31A');
      expect(module.source.effectiveDate, DateTime.utc(2026, 5, 1));
      expect(module.createdAt, DateTime.utc(2026, 10, 11, 8));
      expect(module.reviewedAt, DateTime.utc(2026, 10, 11, 9));
    });

    test('an authored objective and body pass through untouched', () async {
      final (repository, api) = await _repository();
      api.on(
        'GET',
        modulePath(2),
        (_) => json(
          200,
          moduleDetail(2, objective: '  Fixture objective.', body: 'A\n\nB'),
        ),
      );

      final module = await repository.fetchModule('module-2');

      expect(
        (module.objective, module.body),
        ('  Fixture objective.', 'A\n\nB'),
      );
    });

    test('the id is encoded into the path', () async {
      final (repository, api) = await _repository();

      await _failure(repository.fetchModule('a/b?c'));

      expect(api.requests.single.path, '$learnModulesPath/a%2Fb%3Fc');
    });

    test(
      '404 RESOURCE_NOT_FOUND is notFound, which no retry can fix (A5)',
      () async {
        final (repository, api) = await _repository();
        api.on(
          'GET',
          modulePath(9),
          (_) => json(404, envelope('RESOURCE_NOT_FOUND')),
        );

        final error = await _failure(repository.fetchModule('module-9'));

        expect(error, const AppError(AppErrorCode.notFound));
        expect(error.isRetryable, isFalse);
      },
    );

    final malformed = <String, Map<String, Object?>>{
      'a source_id naming another source': _with(
        moduleDetail(1),
        'source_id',
        'another-source',
      ),
      'no articles key': _without(moduleDetail(1), 'articles'),
      'no objective key': _without(moduleDetail(1), 'objective'),
      'a linked Article without a title': _with(moduleDetail(1), 'articles', [
        {
          'id': 'fixture-12',
          'number': '12',
          'part': 'III',
          'chapter': null,
          'title': null,
        },
      ]),
      'an effective date with a time': _with(moduleDetail(1), 'source', {
        'id': 'fixture-source',
        'authority': 'Fixture authority',
        'document': 'Fixture document',
        'source_type': 'constitution',
        'version': '2026-05-01',
        'effective_date': '2026-05-01T00:00:00Z',
      }),
    };
    for (final MapEntry(key: name, value: body) in malformed.entries) {
      test('$name is internal', () async {
        final (repository, api) = await _repository();
        api.on('GET', modulePath(1), (_) => json(200, body));

        expect(
          await _failure(repository.fetchModule('module-1')),
          const AppError(AppErrorCode.internal),
        );
      });
    }
  });

  group('failures map through the shared catalog', () {
    final cases = <String, (FakeRoute, AppErrorCode)>{
      'offline': (offline, AppErrorCode.offline),
      '503': (
        (_) => json(503, envelope('UPSTREAM_UNAVAILABLE')),
        AppErrorCode.upstreamUnavailable,
      ),
      '429': (
        (_) => json(429, envelope('RATE_LIMITED')),
        AppErrorCode.rateLimited,
      ),
      '500 without an envelope': (
        (_) => json(500, null),
        AppErrorCode.internal,
      ),
      'a receive timeout': (
        (request) => throw DioException(
          requestOptions: request,
          type: DioExceptionType.receiveTimeout,
        ),
        AppErrorCode.upstreamUnavailable,
      ),
    };
    for (final MapEntry(key: name, value: (route, code)) in cases.entries) {
      test('$name is ${code.name}', () async {
        final (repository, api) = await _repository();
        api.on('GET', learnModulesPath, route);

        expect(await _failure(repository.fetchModules()), AppError(code));
      });
    }
  });

  test('a cancelled request ends in LearnRequestCancelled, never an error to '
      'show (REQ-FE-010)', () async {
    final (repository, api) = await _repository();
    final answer = Completer<ResponseBody>();
    api.on('GET', learnModulesPath, (_) => answer.future);
    final cancel = CancelToken();

    final arrived = api.arrival('GET', learnModulesPath);
    final request = repository.fetchModules(cancelToken: cancel);
    await arrived;
    cancel.cancel();

    await expectLater(request, throwsA(isA<LearnRequestCancelled>()));
    answer.complete(json(200, noModulesPage));
  });
}
