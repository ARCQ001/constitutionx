/// The loaded Learn modules and their paging — REQ-FE-003, REQ-PERF-003.
///
/// [LearnModuleList] is what `ViewState.success` carries for the Learn screen.
/// Paging lives inside it, as [ModulesNextPage], so the REQ-FE-003 union itself
/// is unchanged: whether a later page exists comes only from the server's
/// `has_next`, and fetching it is idle, in flight, or failed with an inline
/// retry, while every module already loaded stays on screen.
///
/// A later page never repeats a module already shown: if the server's order
/// shifts between requests (a module verified meanwhile), a module already in
/// the list keeps its place and is not added again.
library;

import 'package:freezed_annotation/freezed_annotation.dart';

import '../domain/learn_module.dart';

part 'learn_list.freezed.dart';

@freezed
abstract class LearnModuleList with _$LearnModuleList {
  const factory LearnModuleList({
    required List<LearnModuleSummary> items,

    /// The last page loaded, 1-based.
    required int page,

    /// Whether a later page holds more — the server says so.
    required bool hasNext,
    @Default(ModulesNextPage.idle()) ModulesNextPage next,
  }) = _LearnModuleList;

  const LearnModuleList._();

  /// The list as its first page leaves it.
  factory LearnModuleList.first(LearnModulePage first) => LearnModuleList(
    items: first.items,
    page: first.page,
    hasNext: first.hasNext,
  );

  /// This list with [later] appended: the modules already loaded are kept, in
  /// order, any module already shown is not added twice, and paging is idle.
  LearnModuleList append(LearnModulePage later) {
    final shown = {for (final item in items) item.id};
    return LearnModuleList(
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

/// Fetching the next page of modules.
@freezed
sealed class ModulesNextPage with _$ModulesNextPage {
  /// Nothing in flight.
  const factory ModulesNextPage.idle() = ModulesNextPageIdle;

  /// The next page is in flight; another request waits for it to end.
  const factory ModulesNextPage.loading() = ModulesNextPageLoading;

  /// The next page failed. [message] is already user-safe (section 34);
  /// [retryable] decides the inline action (REQ-ERR-003).
  const factory ModulesNextPage.failed({
    required String message,
    required bool retryable,
  }) = ModulesNextPageFailed;
}
