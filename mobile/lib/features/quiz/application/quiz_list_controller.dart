/// Quiz list state — REQ-FE-001, REQ-FE-003, REQ-FE-010, REQ-PERF-003.
///
/// The `Notifier` layer, shaped like the Learn list: Initial, Loading, Empty
/// (no quiz is served yet), Error, and Success carrying the loaded quizzes with
/// next-page paging inside it. One request is in flight at a time; an answer
/// arriving after a newer request or disposal never writes state.
library;

import 'package:dio/dio.dart';
import 'package:flutter/foundation.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../../core/cache/database_provider.dart';
import '../../../core/errors/app_error.dart';
import '../../../core/network/api_client.dart';
import '../../../shared/models/view_state.dart';
import '../data/quiz_submission_store.dart';
import '../data/remote_quiz_repository.dart';
import '../domain/quiz.dart';
import '../domain/quiz_repository.dart';

final quizRepositoryProvider = Provider<QuizRepository>(
  (ref) => RemoteQuizRepository(ref.watch(apiClientProvider)),
);

final quizSubmissionStoreProvider = Provider<QuizSubmissionStore>(
  (ref) => QuizSubmissionStore(ref.watch(appDatabaseProvider)),
);

/// Fetching the next page: idle, in flight, or failed with an inline retry.
sealed class QuizNextPage {
  const QuizNextPage();
}

final class QuizNextPageIdle extends QuizNextPage {
  const QuizNextPageIdle();
}

final class QuizNextPageLoading extends QuizNextPage {
  const QuizNextPageLoading();
}

final class QuizNextPageFailed extends QuizNextPage {
  const QuizNextPageFailed({required this.message, required this.retryable});

  final String message;
  final bool retryable;
}

@immutable
class QuizList {
  const QuizList({
    required this.items,
    required this.page,
    required this.hasNext,
    this.next = const QuizNextPageIdle(),
  });

  final List<QuizSummary> items;
  final int page;
  final bool hasNext;
  final QuizNextPage next;

  QuizList withNext(QuizNextPage next) =>
      QuizList(items: items, page: page, hasNext: hasNext, next: next);

  /// This list with [later] appended; a quiz already shown is not repeated.
  QuizList append(QuizPage later) {
    final shown = {for (final item in items) item.id};
    return QuizList(
      items: [
        ...items,
        for (final item in later.items)
          if (!shown.contains(item.id)) item,
      ],
      page: later.page,
      hasNext: later.hasNext,
    );
  }
}

final quizListControllerProvider =
    NotifierProvider<QuizListController, ViewState<QuizList>>(
      QuizListController.new,
    );

class QuizListController extends Notifier<ViewState<QuizList>> {
  static const pageSize = 20;

  CancelToken? _inFlight;

  @override
  ViewState<QuizList> build() {
    ref.onDispose(() => _inFlight?.cancel());
    return const ViewState.initial();
  }

  Future<void> load() async {
    final token = _start();
    state = const ViewState.loading();
    try {
      final first = await ref
          .read(quizRepositoryProvider)
          .fetchQuizzes(pageSize: pageSize, cancelToken: token);
      if (!_isCurrent(token)) return;
      state = first.items.isEmpty
          ? const ViewState.empty()
          : ViewState.success(
              QuizList(
                items: first.items,
                page: first.page,
                hasNext: first.hasNext,
              ),
            );
    } on QuizRequestCancelled {
      // Disposed or superseded.
    } on AppError catch (error) {
      if (!_isCurrent(token)) return;
      state = ViewState.error(
        message: error.message,
        retryable: error.isRetryable,
      );
    }
  }

  Future<void> loadNextPage() async {
    final list = switch (state) {
      ViewSuccess(:final data) => data,
      _ => null,
    };
    if (list == null || !list.hasNext || list.next is QuizNextPageLoading) {
      return;
    }
    final token = _start();
    state = ViewState.success(list.withNext(const QuizNextPageLoading()));
    try {
      final later = await ref
          .read(quizRepositoryProvider)
          .fetchQuizzes(
            page: list.page + 1,
            pageSize: pageSize,
            cancelToken: token,
          );
      if (!_isCurrent(token)) return;
      state = ViewState.success(list.append(later));
    } on QuizRequestCancelled {
      // Disposed or superseded.
    } on AppError catch (error) {
      if (!_isCurrent(token)) return;
      state = ViewState.success(
        list.withNext(
          QuizNextPageFailed(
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

/// The clock submissions are stamped with.
final quizClockProvider = Provider<DateTime Function()>(
  (ref) => ref.watch(localClockProvider),
);
