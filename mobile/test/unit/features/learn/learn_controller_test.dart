// Learn list and module state — REQ-FE-003, REQ-FE-010, REQ-PERF-003; ADR
// 0013 (A5).
//
// The controllers over a scripted repository: the union's transitions, paging
// that never repeats a module and keeps every loaded one through a failure,
// at most one request in flight, and answers that arrive too late never
// written. No widget and no HTTP.

import 'dart:async';

import 'package:constitutionx/core/errors/app_error.dart';
import 'package:constitutionx/features/learn/application/learn_controller.dart';
import 'package:constitutionx/features/learn/application/learn_list.dart';
import 'package:constitutionx/features/learn/application/learn_module_controller.dart';
import 'package:constitutionx/features/learn/domain/learn_module.dart';
import 'package:constitutionx/features/learn/domain/learn_repository.dart';
import 'package:constitutionx/shared/models/view_state.dart';
import 'package:dio/dio.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';

LearnModuleSummary _module(int order) => LearnModuleSummary(
  id: 'module-$order',
  title: 'Fixture module $order',
  articleCount: 2,
  verificationStatus: VerificationStatus.verified,
  orderIndex: order,
);

LearnModulePage _page(List<int> orders, {int page = 1, bool hasNext = false}) =>
    LearnModulePage(
      items: [for (final order in orders) _module(order)],
      page: page,
      pageSize: 20,
      total: orders.length,
      hasNext: hasNext,
    );

final _detail = LearnModuleDetail(
  id: 'module-7',
  title: '[Fixture module 7]',
  verificationStatus: VerificationStatus.verified,
  createdAt: DateTime.utc(2026, 10, 11),
  updatedAt: DateTime.utc(2026, 10, 11),
  source: const ModuleSource(
    id: 's',
    authority: 'Fixture authority',
    document: 'Fixture document',
    version: '1',
  ),
  articles: const [],
);

/// Answers each request with the next scripted completer.
class _ScriptedRepository implements LearnRepository {
  final pages = <Completer<LearnModulePage>>[];
  final details = <Completer<LearnModuleDetail>>[];
  final requestedPages = <int>[];
  final tokens = <CancelToken?>[];

  @override
  Future<LearnModulePage> fetchModules({
    int page = 1,
    int pageSize = 20,
    CancelToken? cancelToken,
  }) {
    requestedPages.add(page);
    tokens.add(cancelToken);
    final next = Completer<LearnModulePage>();
    pages.add(next);
    cancelToken?.whenCancel.then((_) {
      if (!next.isCompleted) next.completeError(const LearnRequestCancelled());
    });
    return next.future;
  }

  @override
  Future<LearnModuleDetail> fetchModule(String id, {CancelToken? cancelToken}) {
    final next = Completer<LearnModuleDetail>();
    details.add(next);
    return next.future;
  }
}

(ProviderContainer, _ScriptedRepository) _container() {
  final repository = _ScriptedRepository();
  final container = ProviderContainer(
    overrides: [learnRepositoryProvider.overrideWithValue(repository)],
  );
  addTearDown(container.dispose);
  return (container, repository);
}

LearnModuleList _list(ProviderContainer container) =>
    (container.read(learnControllerProvider) as ViewSuccess<LearnModuleList>)
        .data;

List<int?> _orders(ProviderContainer container) => [
  for (final module in _list(container).items) module.orderIndex,
];

void main() {
  test('starts Initial, shows Loading while asked, then Success', () async {
    final (container, repository) = _container();
    final notifier = container.read(learnControllerProvider.notifier);
    expect(
      container.read(learnControllerProvider),
      isA<ViewInitial<Object?>>(),
    );

    final load = notifier.load();
    expect(
      container.read(learnControllerProvider),
      isA<ViewLoading<Object?>>(),
    );
    repository.pages.single.complete(_page([1, 2], hasNext: true));
    await load;

    expect(_orders(container), [1, 2]);
    expect(_list(container).hasNext, isTrue);
  });

  test('no served module is Empty, never Success([]) (REQ-UIX-009)', () async {
    final (container, repository) = _container();
    final load = container.read(learnControllerProvider.notifier).load();
    repository.pages.single.complete(_page([]));
    await load;

    expect(container.read(learnControllerProvider), isA<ViewEmpty<Object?>>());
  });

  for (final code in [AppErrorCode.offline, AppErrorCode.authSessionExpired]) {
    test('a ${code.name} failure is Error with its catalog message and '
        'retryability', () async {
      final (container, repository) = _container();
      final load = container.read(learnControllerProvider.notifier).load();
      repository.pages.single.completeError(AppError(code));
      await load;

      expect(
        container.read(learnControllerProvider),
        ViewState<LearnModuleList>.error(
          message: code.message,
          retryable: code.isRetryable,
        ),
      );
    });
  }

  test('the next page is appended in order, and a module already shown is '
      'never repeated', () async {
    final (container, repository) = _container();
    final notifier = container.read(learnControllerProvider.notifier);
    final first = notifier.load();
    repository.pages[0].complete(_page([1, 2, 3], hasNext: true));
    await first;

    final next = notifier.loadNextPage();
    expect(_list(container).next, const ModulesNextPage.loading());
    // The server's order shifted: module 3 comes back on page 2.
    repository.pages[1].complete(_page([3, 4], page: 2));
    await next;

    expect(repository.requestedPages, [1, 2]);
    expect(_orders(container), [1, 2, 3, 4]);
    expect(_list(container).hasNext, isFalse);
    expect(_list(container).next, const ModulesNextPage.idle());
  });

  test('a failed next page keeps every loaded module and its retry loads the '
      'same page again', () async {
    final (container, repository) = _container();
    final notifier = container.read(learnControllerProvider.notifier);
    final first = notifier.load();
    repository.pages[0].complete(_page([1, 2], hasNext: true));
    await first;

    final failed = notifier.loadNextPage();
    repository.pages[1].completeError(const AppError(AppErrorCode.offline));
    await failed;
    expect(_orders(container), [1, 2]);
    expect(
      _list(container).next,
      ModulesNextPage.failed(
        message: AppErrorCode.offline.messageKeepingContent,
        retryable: true,
      ),
    );

    final retry = notifier.loadNextPage();
    repository.pages[2].complete(_page([3], page: 2));
    await retry;

    expect(repository.requestedPages, [1, 2, 2]);
    expect(_orders(container), [1, 2, 3]);
  });

  test(
    'a next page is never asked for twice at once, nor past the last',
    () async {
      final (container, repository) = _container();
      final notifier = container.read(learnControllerProvider.notifier);
      final first = notifier.load();
      repository.pages[0].complete(_page([1], hasNext: true));
      await first;

      final next = notifier.loadNextPage();
      unawaited(notifier.loadNextPage()); // ignored: one is in flight
      repository.pages[1].complete(_page([2], page: 2));
      await next;
      await notifier.loadNextPage(); // ignored: the server said no more

      expect(repository.requestedPages, [1, 2]);
    },
  );

  test('a reload supersedes the request in flight, whose late answer is '
      'never written', () async {
    final (container, repository) = _container();
    final notifier = container.read(learnControllerProvider.notifier);
    final stale = notifier.load();
    final fresh = notifier.load();

    expect(repository.tokens.first!.isCancelled, isTrue);
    repository.pages[1].complete(_page([5]));
    await fresh;
    await stale;

    expect(_orders(container), [5]);
  });

  test('disposal cancels the request in flight (REQ-FE-010)', () async {
    final repository = _ScriptedRepository();
    final container = ProviderContainer(
      overrides: [learnRepositoryProvider.overrideWithValue(repository)],
    );
    final load = container.read(learnControllerProvider.notifier).load();

    container.dispose();
    await load;

    expect(repository.tokens.single!.isCancelled, isTrue);
  });

  group('one module', () {
    test('loads to Success with the module as served', () async {
      final (container, repository) = _container();
      final provider = learnModuleControllerProvider('module-7');
      final sub = container.listen(provider, (_, _) {});
      addTearDown(sub.close);

      final load = container.read(provider.notifier).load();
      expect(container.read(provider), isA<ViewLoading<Object?>>());
      repository.details.single.complete(_detail);
      await load;

      expect(container.read(provider), ViewState.success(_detail));
    });

    test('a module the server does not serve is a non-retryable Error, so '
        'the screen offers the way back (A5)', () async {
      final (container, repository) = _container();
      final provider = learnModuleControllerProvider('module-9');
      final sub = container.listen(provider, (_, _) {});
      addTearDown(sub.close);

      final load = container.read(provider.notifier).load();
      repository.details.single.completeError(
        const AppError(AppErrorCode.notFound),
      );
      await load;

      expect(
        container.read(provider),
        ViewState<LearnModuleDetail>.error(
          message: AppErrorCode.notFound.message,
          retryable: false,
        ),
      );
    });
  });
}
