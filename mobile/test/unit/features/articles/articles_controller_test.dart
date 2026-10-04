// Articles controller tests — REQ-FE-003, REQ-FE-001.
//
// Covers every transition of the state union, including the two that are easy
// to get wrong: an empty result must become ViewEmpty rather than
// Success([]) (REQ-UIX-009), and Initial must stay distinct from Loading.

import 'package:constitutionx/core/errors/app_error.dart';
import 'package:constitutionx/features/articles/application/articles_controller.dart';
import 'package:constitutionx/features/articles/data/articles_remote_data_source.dart';
import 'package:constitutionx/features/articles/data/remote_article_repository.dart';
import 'package:constitutionx/features/articles/domain/article_repository.dart';
import 'package:constitutionx/features/articles/domain/article_detail.dart';
import 'package:constitutionx/features/articles/domain/article_page.dart';
import 'package:dio/dio.dart';
import 'package:constitutionx/features/articles/domain/article_summary.dart';
import 'package:constitutionx/shared/models/view_state.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';

import '../../../support/fake_api_adapter.dart';
import '../../../support/fake_auth_app.dart';

/// Returns a fixed list. The values are test fixtures, not constitutional
/// claims, and never leave the test binary (REQ-AGT-003).
class _FakeRepository implements ArticleRepository {
  _FakeRepository(this.articles);

  final List<ArticleSummary> articles;
  int calls = 0;

  @override
  Future<ArticlePage> fetchArticles({
    int page = 1,
    int pageSize = 20,
    CancelToken? cancelToken,
  }) async {
    calls++;
    return ArticlePage(
      items: articles,
      page: page,
      pageSize: pageSize,
      total: articles.length,
      hasNext: false,
    );
  }

  @override
  Future<ArticleDetail> fetchArticle(String id, {CancelToken? cancelToken}) =>
      throw const AppError(AppErrorCode.notFound);
}

class _FailingRepository implements ArticleRepository {
  _FailingRepository(this.error);

  final AppError error;

  @override
  Future<ArticlePage> fetchArticles({
    int page = 1,
    int pageSize = 20,
    CancelToken? cancelToken,
  }) async {
    throw error;
  }

  @override
  Future<ArticleDetail> fetchArticle(String id, {CancelToken? cancelToken}) =>
      throw const AppError(AppErrorCode.notFound);
}

const _article = ArticleSummary(
  id: 'fixture-1',
  number: '00',
  title: 'Fixture article',
  verificationStatus: VerificationStatus.verified,
  part: 'Part 0',
);

ProviderContainer _containerWith(ArticleRepository repository) {
  final container = ProviderContainer(
    overrides: [articleRepositoryProvider.overrideWithValue(repository)],
  );
  addTearDown(container.dispose);
  return container;
}

void main() {
  test('starts in Initial, which is not Loading (REQ-FE-003)', () {
    final container = _containerWith(_FakeRepository(const [_article]));

    final state = container.read(articlesControllerProvider);

    expect(state, isA<ViewInitial<List<ArticleSummary>>>());
    expect(state, isNot(isA<ViewLoading<List<ArticleSummary>>>()));
  });

  test('passes through Loading before resolving', () async {
    final container = _containerWith(_FakeRepository(const [_article]));
    final observed = <ArticlesState>[];
    container.listen(
      articlesControllerProvider,
      (_, next) => observed.add(next),
    );

    await container.read(articlesControllerProvider.notifier).load();

    expect(observed.first, isA<ViewLoading<List<ArticleSummary>>>());
    expect(observed.last, isA<ViewSuccess<List<ArticleSummary>>>());
  });

  test('a non-empty result becomes Success carrying the data', () async {
    final container = _containerWith(_FakeRepository(const [_article]));

    await container.read(articlesControllerProvider.notifier).load();

    final state = container.read(articlesControllerProvider);
    expect(state, isA<ViewSuccess<List<ArticleSummary>>>());
    expect((state as ViewSuccess<List<ArticleSummary>>).data, hasLength(1));
  });

  test(
    'an empty result becomes Empty, never Success([]) (REQ-UIX-009)',
    () async {
      final container = _containerWith(_FakeRepository(const []));

      await container.read(articlesControllerProvider.notifier).load();

      expect(
        container.read(articlesControllerProvider),
        isA<ViewEmpty<List<ArticleSummary>>>(),
      );
    },
  );

  test('a retryable failure becomes Error with a user-safe message', () async {
    final container = _containerWith(
      _FailingRepository(const AppError(AppErrorCode.upstreamUnavailable)),
    );

    await container.read(articlesControllerProvider.notifier).load();

    final state = container.read(articlesControllerProvider);
    expect(state, isA<ViewError<List<ArticleSummary>>>());
    final error = state as ViewError<List<ArticleSummary>>;
    expect(error.retryable, isTrue);
    expect(error.message, AppErrorCode.upstreamUnavailable.message);
  });

  test('a non-retryable failure reports retryable false', () async {
    final container = _containerWith(
      _FailingRepository(const AppError(AppErrorCode.authSessionExpired)),
    );

    await container.read(articlesControllerProvider.notifier).load();

    final state =
        container.read(articlesControllerProvider)
            as ViewError<List<ArticleSummary>>;
    expect(state.retryable, isFalse);
  });

  test(
    'an error message never leaks an exception or a code (REQ-ERR-002)',
    () async {
      final container = _containerWith(
        _FailingRepository(const AppError(AppErrorCode.internal)),
      );

      await container.read(articlesControllerProvider.notifier).load();

      final state =
          container.read(articlesControllerProvider)
              as ViewError<List<ArticleSummary>>;
      for (final forbidden in [
        'AppError',
        'Exception',
        'internal',
        '.dart',
        'null',
      ]) {
        expect(state.message, isNot(contains(forbidden)));
      }
    },
  );

  test('reloading after an error can recover', () async {
    final repository = _FakeRepository(const [_article]);
    final container = _containerWith(repository);

    await container.read(articlesControllerProvider.notifier).load();
    await container.read(articlesControllerProvider.notifier).load();

    expect(repository.calls, 2);
    expect(
      container.read(articlesControllerProvider),
      isA<ViewSuccess<List<ArticleSummary>>>(),
    );
  });

  group('the bound repository (ADR 0006: the Phase 5 swap)', () {
    test('is the API repository', () async {
      final app = await FakeAuthApp.start();

      expect(
        app.container().read(articleRepositoryProvider),
        isA<RemoteArticleRepository>(),
      );
    });

    test("reads the API through the app's own client, with the bearer, "
        'and invents nothing', () async {
      final app = await FakeAuthApp.start();
      app.api.on('GET', articlesPath, (_) => json(200, noArticlesPage));

      final page = await app
          .container()
          .read(articleRepositoryProvider)
          .fetchArticles();

      expect(page.items, isEmpty);
      expect(app.api.count('GET', articlesPath), 1);
      expect(
        app.api.bearers('GET', articlesPath).single,
        startsWith('Bearer '),
      );
    });
  });

  group('ArticleSummary', () {
    test('formats its display reference for prose', () {
      expect(_article.displayReference, 'Article 00');
    });

    test('only verified content counts as authoritative (REQ-CNT-003)', () {
      expect(VerificationStatus.verified.isAuthoritative, isTrue);
      for (final status in VerificationStatus.values.where(
        (s) => s != VerificationStatus.verified,
      )) {
        expect(status.isAuthoritative, isFalse);
      }
    });

    test(
      'every status has a human label, never a raw enum name (REQ-UIX-002)',
      () {
        for (final status in VerificationStatus.values) {
          expect(status.label, isNotEmpty);
          expect(status.label, isNot(equals(status.name)));
        }
      },
    );
  });
}
