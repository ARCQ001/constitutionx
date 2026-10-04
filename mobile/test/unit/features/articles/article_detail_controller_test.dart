// The Article detail controller — REQ-FE-003, REQ-FE-010, REQ-ERR-003; ADR
// 0012 (mobile contract); ADR 0007.
//
// Keyed by id and auto-disposed: once nothing listens it goes, cancelling its
// request, and no late answer writes state. A served Article is Success; one
// the server does not serve is notFound, which cannot be retried.

import 'package:constitutionx/core/errors/app_error.dart';
import 'package:constitutionx/features/articles/application/article_detail_controller.dart';
import 'package:constitutionx/features/articles/application/articles_controller.dart';
import 'package:constitutionx/features/articles/domain/article_detail.dart';
import 'package:constitutionx/shared/models/view_state.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';

import '../../../support/detail_article_repository.dart';

const _id = 'fixture-id-1';

(DetailArticleRepository, ProviderContainer) _detail({
  bool ignoreCancel = false,
}) {
  final repository = DetailArticleRepository(ignoreCancel: ignoreCancel);
  final container = ProviderContainer(
    overrides: [articleRepositoryProvider.overrideWithValue(repository)],
  );
  addTearDown(container.dispose);
  return (repository, container);
}

/// Keeps the auto-disposed controller for [id] alive, as the screen does,
/// and returns the subscription that does so.
ProviderSubscription<ArticleDetailState> _watch(
  ProviderContainer container, [
  String id = _id,
]) => container.listen(articleDetailControllerProvider(id), (_, _) {});

ArticleDetailController _controller(
  ProviderContainer container, [
  String id = _id,
]) => container.read(articleDetailControllerProvider(id).notifier);

void main() {
  test('starts in Initial, and loads through Loading to Success', () async {
    final (repository, container) = _detail();
    final states = <ArticleDetailState>[];
    container.listen(
      articleDetailControllerProvider(_id),
      (_, next) => states.add(next),
      fireImmediately: true,
    );

    final load = _controller(container).load();
    final detail = fixtureDetail();
    repository.fetches.single.succeed(detail);
    await load;

    expect(repository.fetches.single.id, _id);
    expect(states, [
      const ViewState<ArticleDetail>.initial(),
      const ViewState<ArticleDetail>.loading(),
      ViewState<ArticleDetail>.success(detail),
    ]);
  });

  test('each id has its own controller, which loads its own Article', () async {
    final (repository, container) = _detail();
    _watch(container, 'fixture-a');
    _watch(container, 'fixture-b');

    final a = _controller(container, 'fixture-a').load();
    final b = _controller(container, 'fixture-b').load();
    repository.fetches[0].succeed(fixtureDetail(id: 'fixture-a', number: '1'));
    repository.fetches[1].succeed(fixtureDetail(id: 'fixture-b', number: '2'));
    await Future.wait([a, b]);

    expect(
      [for (final f in repository.fetches) f.id],
      ['fixture-a', 'fixture-b'],
    );
    ArticleDetail shown(String id) =>
        (container.read(articleDetailControllerProvider(id))
                as ViewSuccess<ArticleDetail>)
            .data;
    expect(shown('fixture-a').number, '1');
    expect(shown('fixture-b').number, '2');
  });

  test('an Article the server does not serve is notFound, which cannot be '
      'retried (ADR 0007)', () async {
    final (repository, container) = _detail();
    _watch(container);

    final load = _controller(container).load();
    repository.fetches.single.fail(AppErrorCode.notFound);
    await load;

    expect(
      container.read(articleDetailControllerProvider(_id)),
      ViewState<ArticleDetail>.error(
        message: AppErrorCode.notFound.message,
        retryable: false,
      ),
    );
  });

  test(
    'a retryable failure is offered again, and a retry can recover',
    () async {
      final (repository, container) = _detail();
      _watch(container);

      var load = _controller(container).load();
      repository.fetches.last.fail(AppErrorCode.upstreamUnavailable);
      await load;
      expect(
        container.read(articleDetailControllerProvider(_id)),
        ViewState<ArticleDetail>.error(
          message: AppErrorCode.upstreamUnavailable.message,
          retryable: true,
        ),
      );

      load = _controller(container).load();
      repository.fetches.last.succeed(fixtureDetail());
      await load;
      expect(repository.fetches, hasLength(2));
      expect(
        container.read(articleDetailControllerProvider(_id)),
        isA<ViewSuccess<ArticleDetail>>(),
      );
    },
  );

  group('cancellation (REQ-FE-010)', () {
    test('when nothing listens any more the controller is disposed, and its '
        'request cancelled', () async {
      final (repository, container) = _detail();
      final subscription = _watch(container);

      final load = _controller(container).load();
      final fetch = repository.fetches.single;
      subscription.close();
      await container.pump(); // the auto-dispose runs

      expect(fetch.cancelToken!.isCancelled, isTrue);
      await expectLater(load, completes);
      expect(container.exists(articleDetailControllerProvider(_id)), isFalse);
    });

    test('an answer that arrives after disposal writes nothing', () async {
      final (repository, container) = _detail(ignoreCancel: true);
      final subscription = _watch(container);

      final load = _controller(container).load();
      subscription.close();
      await container.pump();
      repository.fetches.single.succeed(fixtureDetail());
      await load;

      // Opened again, it starts afresh.
      expect(
        container.read(articleDetailControllerProvider(_id)),
        const ViewState<ArticleDetail>.initial(),
      );
    });

    test('a newer load supersedes the one in flight', () async {
      final (repository, container) = _detail(ignoreCancel: true);
      _watch(container);

      final first = _controller(container).load();
      final second = _controller(container).load();
      final [stale, current] = repository.fetches;
      expect(stale.cancelToken!.isCancelled, isTrue);
      current.succeed(fixtureDetail(number: 'new'));
      stale.succeed(fixtureDetail(number: 'old')); // late: dropped
      await Future.wait([first, second]);

      expect(
        (container.read(articleDetailControllerProvider(_id))
                as ViewSuccess<ArticleDetail>)
            .data
            .number,
        'new',
      );
    });
  });
}
