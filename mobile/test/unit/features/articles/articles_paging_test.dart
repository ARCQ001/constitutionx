// Articles paging in the controller — REQ-PERF-003, REQ-FE-003, REQ-FE-010,
// REQ-CACHE-010; ADR 0012 (D-M1).
//
// Paging is a sub-state of Success: whether a later page exists comes only
// from the server's has_next, one page is in flight at a time, a failure keeps
// every loaded Article, and nothing is written after the controller is gone.

import 'package:constitutionx/core/errors/app_error.dart';
import 'package:constitutionx/features/articles/application/articles_controller.dart';
import 'package:constitutionx/features/articles/application/articles_list.dart';
import 'package:constitutionx/shared/models/view_state.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';

import '../../../support/paged_article_repository.dart';

typedef _Paging = (PagedArticleRepository, ProviderContainer);

_Paging _paging({bool ignoreCancel = false, bool tearDown = true}) {
  final repository = PagedArticleRepository(ignoreCancel: ignoreCancel);
  final container = ProviderContainer(
    overrides: [articleRepositoryProvider.overrideWithValue(repository)],
  );
  if (tearDown) addTearDown(container.dispose);
  return (repository, container);
}

ArticlesController _controller(ProviderContainer c) =>
    c.read(articlesControllerProvider.notifier);

ArticleList _list(ProviderContainer c) =>
    (c.read(articlesControllerProvider) as ViewSuccess<ArticleList>).data;

/// Loads a first page of [count] Articles that says whether more follow.
Future<void> _firstPage(
  _Paging paging, {
  int count = 20,
  required bool hasNext,
}) async {
  final (repository, container) = paging;
  final load = _controller(container).load();
  repository.fetches.last.succeed(count, hasNext: hasNext);
  await load;
}

void main() {
  test(
    'the first page is page 1 of 20, and keeps the server\'s has_next',
    () async {
      final paging = _paging();
      final (repository, container) = paging;

      await _firstPage(paging, hasNext: true);

      final fetch = repository.fetches.single;
      expect((fetch.page, fetch.pageSize), (1, ArticlesController.pageSize));
      expect(ArticlesController.pageSize, 20);
      final list = _list(container);
      expect(list.items, hasLength(20));
      expect(
        (list.page, list.hasNext, list.next),
        (1, true, const NextPage.idle()),
      );
    },
  );

  test('the next page is appended: loaded Articles stay, in order and as the '
      'same objects', () async {
    final paging = _paging();
    final (repository, container) = paging;
    await _firstPage(paging, hasNext: true);
    final before = _list(container).items;

    final next = _controller(container).loadNextPage();
    expect(_list(container).next, const NextPage.loading());
    expect(_list(container).items, same(before)); // still on screen
    repository.fetches.last.succeed(5, hasNext: false);
    await next;

    expect(repository.pages, [1, 2]);
    final list = _list(container);
    expect(list.items, hasLength(25));
    for (var i = 0; i < before.length; i++) {
      expect(list.items[i], same(before[i]));
    }
    expect(list.items.last.id, fixtureId(2, 4));
    expect(
      (list.page, list.hasNext, list.next),
      (2, false, const NextPage.idle()),
    );
  });

  test('once has_next is false, no other page is asked for', () async {
    final paging = _paging();
    final (repository, container) = paging;
    await _firstPage(paging, hasNext: false);

    await _controller(container).loadNextPage();
    await _controller(container).loadNextPage();

    expect(repository.pages, [1]);
  });

  test('has_next decides, never the page length (D-M1)', () async {
    final full = _paging();
    await _firstPage(full, count: 20, hasNext: false);
    await _controller(full.$2).loadNextPage();
    expect(full.$1.pages, [1]); // a full page, but the server says no more

    final short = _paging();
    await _firstPage(short, count: 3, hasNext: true);
    final next = _controller(short.$2).loadNextPage();
    expect(short.$1.pages, [1, 2]); // a short page, but the server says more
    short.$1.fetches.last.succeed(0, hasNext: false);
    await next;
  });

  test('a page in flight is never asked for twice', () async {
    final paging = _paging();
    final (repository, container) = paging;
    await _firstPage(paging, hasNext: true);

    final first = _controller(container).loadNextPage();
    final second = _controller(container).loadNextPage();
    final third = _controller(container).loadNextPage();
    expect(repository.pages, [1, 2]);
    repository.fetches.last.succeed(20, hasNext: true);
    await Future.wait([first, second, third]);

    expect(repository.pages, [1, 2]);
    expect(_list(container).items, hasLength(40));
  });

  test('only a showing list pages: nothing is asked for from Initial, Empty '
      'or Error', () async {
    final (repository, container) = _paging();
    await _controller(container).loadNextPage(); // Initial
    expect(repository.fetches, isEmpty);

    var load = _controller(container).load();
    repository.fetches.last.succeed(0, hasNext: true);
    await load;
    expect(
      container.read(articlesControllerProvider),
      isA<ViewEmpty<ArticleList>>(),
    );
    await _controller(container).loadNextPage();

    load = _controller(container).load();
    repository.fetches.last.fail(AppErrorCode.upstreamUnavailable);
    await load;
    expect(
      container.read(articlesControllerProvider),
      isA<ViewError<ArticleList>>(),
    );
    await _controller(container).loadNextPage();

    expect(repository.pages, [1, 1]);
  });

  group('a failed next page', () {
    test('keeps every loaded Article and reports a user-safe, retryable '
        'failure', () async {
      final paging = _paging();
      final (repository, container) = paging;
      await _firstPage(paging, hasNext: true);
      final before = _list(container).items;

      final next = _controller(container).loadNextPage();
      repository.fetches.last.fail(AppErrorCode.upstreamUnavailable);
      await next;

      final list = _list(container);
      expect(list.items, same(before));
      expect((list.page, list.hasNext), (1, true));
      expect(
        list.next,
        NextPage.failed(
          message: AppErrorCode.upstreamUnavailable.message,
          retryable: true,
        ),
      );
    });

    test('is retried as the same page, which is then appended', () async {
      final paging = _paging();
      final (repository, container) = paging;
      await _firstPage(paging, hasNext: true);
      var next = _controller(container).loadNextPage();
      repository.fetches.last.fail(AppErrorCode.offline);
      await next;

      next = _controller(container).loadNextPage();
      expect(_list(container).next, const NextPage.loading());
      repository.fetches.last.succeed(20, hasNext: false);
      await next;

      expect(repository.pages, [1, 2, 2]);
      final list = _list(container);
      expect(list.items, hasLength(40));
      expect(
        (list.page, list.hasNext, list.next),
        (2, false, const NextPage.idle()),
      );
    });

    test('that cannot be retried says so (ADR 0007)', () async {
      final paging = _paging();
      final (repository, container) = paging;
      await _firstPage(paging, hasNext: true);

      final next = _controller(container).loadNextPage();
      repository.fetches.last.fail(AppErrorCode.notFound);
      await next;

      expect(
        _list(container).next,
        isA<NextPageFailed>().having((f) => f.retryable, 'retryable', isFalse),
      );
    });
  });

  group('cancellation (REQ-FE-010)', () {
    test('disposing the controller cancels the page in flight, and nothing '
        'is written', () async {
      final paging = _paging(tearDown: false);
      final (repository, container) = paging;
      await _firstPage(paging, hasNext: true);

      final next = _controller(container).loadNextPage();
      final fetch = repository.fetches.last;
      container.dispose();

      expect(fetch.cancelToken!.isCancelled, isTrue);
      await expectLater(next, completes);
    });

    test('a purge on sign-out cancels the first load, and its late answer is '
        'dropped (REQ-CACHE-010)', () async {
      final (repository, container) = _paging(ignoreCancel: true);

      final load = _controller(container).load();
      final fetch = repository.fetches.single;
      container.invalidate(articlesControllerProvider);
      expect(
        container.read(articlesControllerProvider),
        isA<ViewInitial<ArticleList>>(),
      );
      expect(fetch.cancelToken!.isCancelled, isTrue);
      fetch.succeed(20, hasNext: true);
      await load;

      expect(
        container.read(articlesControllerProvider),
        isA<ViewInitial<ArticleList>>(),
      );
    });

    test('a purge drops a next page that answers anyway', () async {
      final paging = _paging(ignoreCancel: true);
      final (repository, container) = paging;
      await _firstPage(paging, hasNext: true);

      final next = _controller(container).loadNextPage();
      container.invalidate(articlesControllerProvider);
      container.read(articlesControllerProvider);
      repository.fetches.last.succeed(20, hasNext: false);
      await next;

      expect(
        container.read(articlesControllerProvider),
        isA<ViewInitial<ArticleList>>(),
      );
    });

    test('a newer first load supersedes a page in flight', () async {
      final paging = _paging(ignoreCancel: true);
      final (repository, container) = paging;
      await _firstPage(paging, hasNext: true);

      final next = _controller(container).loadNextPage();
      final stale = repository.fetches.last;
      final reload = _controller(container).load();
      expect(stale.cancelToken!.isCancelled, isTrue);
      stale.succeed(20, hasNext: true); // arrives late: dropped
      repository.fetches.last.succeed(3, hasNext: false);
      await Future.wait([next, reload]);

      expect(repository.pages, [1, 2, 1]);
      final list = _list(container);
      expect(list.items, hasLength(3));
      expect((list.page, list.hasNext), (1, false));
    });
  });
}
