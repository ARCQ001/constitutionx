/// Learn list state — REQ-FE-001, REQ-FE-002, REQ-FE-003, REQ-FE-010.
///
/// The `Notifier` layer. It owns the [ViewState] transitions and nothing else:
/// no HTTP, no formatting, no widget concerns. Paging (REQ-PERF-003) is a
/// sub-state of Success: see [LearnModuleList]. One request is in flight at a
/// time, under a [CancelToken] cancelled when the controller is disposed — a
/// sign-out purge (REQ-CACHE-010) — or when a newer request supersedes it. An
/// answer that arrives after either never writes state.
library;

import 'package:dio/dio.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../../core/errors/app_error.dart';
import '../../../core/network/api_client.dart';
import '../../../shared/models/view_state.dart';
import '../data/learn_remote_data_source.dart';
import '../data/remote_learn_repository.dart';
import '../domain/learn_repository.dart';
import 'learn_list.dart';
import 'learn_use_cases.dart';

/// The active repository implementation: the API, over the app's one client
/// (request id, bearer, refresh-once — ADR 0011).
final learnRepositoryProvider = Provider<LearnRepository>(
  (ref) => RemoteLearnRepository(
    LearnRemoteDataSource(ref.watch(apiClientProvider)),
  ),
);

final loadLearnModulesProvider = Provider<LoadLearnModules>(
  (ref) => LoadLearnModules(ref.watch(learnRepositoryProvider)),
);

typedef LearnState = ViewState<LearnModuleList>;

final learnControllerProvider = NotifierProvider<LearnController, LearnState>(
  LearnController.new,
);

class LearnController extends Notifier<LearnState> {
  /// The server's default page size (section 9.4).
  static const pageSize = 20;

  /// The one request in flight, if any.
  CancelToken? _inFlight;

  /// Starts at [ViewInitial]: nothing requested yet (REQ-FE-003).
  @override
  LearnState build() {
    ref.onDispose(() => _inFlight?.cancel());
    return const ViewState.initial();
  }

  /// Loads the first page. No served module is [ViewEmpty], never
  /// `Success([])` (REQ-UIX-009).
  Future<void> load() async {
    final token = _start();
    state = const ViewState.loading();
    try {
      final first = await ref.read(loadLearnModulesProvider)(
        pageSize: pageSize,
        cancelToken: token,
      );
      if (!_isCurrent(token)) return;
      state = first.items.isEmpty
          ? const ViewState.empty()
          : ViewState.success(LearnModuleList.first(first));
    } on LearnRequestCancelled {
      // Disposed or superseded: there is no one to tell.
    } on AppError catch (error) {
      // Already user-safe (section 34). Nothing else is caught: an unexpected
      // exception is a defect and must surface (section 41.5).
      if (!_isCurrent(token)) return;
      state = ViewState.error(
        message: error.message,
        retryable: error.isRetryable,
      );
    }
  }

  /// Loads the page after the last one and appends it. Does nothing unless
  /// the list is showing, the server said a later page exists, and no page is
  /// in flight, so it is safe to call on every scroll. A failure keeps every
  /// loaded module and offers the inline retry, which calls this again.
  Future<void> loadNextPage() async {
    final list = switch (state) {
      ViewSuccess(:final data) => data,
      _ => null,
    };
    if (list == null || !list.hasNext || list.next is ModulesNextPageLoading) {
      return;
    }
    final token = _start();
    state = ViewState.success(
      list.copyWith(next: const ModulesNextPage.loading()),
    );
    try {
      final later = await ref.read(loadLearnModulesProvider)(
        page: list.page + 1,
        pageSize: pageSize,
        cancelToken: token,
      );
      if (!_isCurrent(token)) return;
      state = ViewState.success(list.append(later));
    } on LearnRequestCancelled {
      // Disposed or superseded: there is no one to tell.
    } on AppError catch (error) {
      if (!_isCurrent(token)) return;
      state = ViewState.success(
        list.copyWith(
          next: ModulesNextPage.failed(
            // Every loaded row stays: say so (an interim offline wording).
            message: error.messageKeepingContent,
            retryable: error.isRetryable,
          ),
        ),
      );
    }
  }

  CancelToken _start() {
    _inFlight?.cancel();
    return _inFlight = CancelToken();
  }

  bool _isCurrent(CancelToken token) => ref.mounted && !token.isCancelled;
}
