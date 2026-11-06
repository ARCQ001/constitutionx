/// Continue learning — section 4 (Home), section 24; REQ-FE-003.
///
/// The Home dashboard's only derived content: the items the server says are in
/// progress, latest change first, at most [limit], each with its served title
/// read through the owning module's repository (REQ-MOD-002). Nothing is
/// recommended or ranked: it is exactly what the user left in progress. An
/// item whose title cannot be read (unserved since, or offline) is left out
/// rather than shown without one.
library;

import 'package:flutter/foundation.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../../core/errors/app_error.dart';
import '../../../shared/models/view_state.dart';
import '../../articles/application/articles_controller.dart';
import '../../learn/application/learn_controller.dart';
import '../../progress/domain/progress.dart';

@immutable
class ContinueItem {
  const ContinueItem({required this.key, required this.title, this.eyebrow});

  final ContentKey key;
  final String title;

  /// "Article 21" or "Module" — what kind of thing it is.
  final String? eyebrow;
}

final homeControllerProvider =
    NotifierProvider<HomeController, ViewState<List<ContinueItem>>>(
      HomeController.new,
    );

class HomeController extends Notifier<ViewState<List<ContinueItem>>> {
  static const limit = 3;

  List<ContentKey> _resolved = const [];
  int _request = 0;

  @override
  ViewState<List<ContinueItem>> build() => const ViewState.initial();

  /// Resolves titles for [inProgress] (latest first). Does nothing when the
  /// same items were already resolved.
  Future<void> show(List<ProgressItem> inProgress) async {
    final keys = [
      for (final item in inProgress.take(limit))
        if (item.key.content != ProgressContent.quiz) item.key,
    ];
    if (listEquals(keys, _resolved) && state is! ViewInitial) return;
    _resolved = keys;
    final request = ++_request;
    if (keys.isEmpty) {
      state = const ViewState.empty();
      return;
    }
    state = const ViewState.loading();
    final items = <ContinueItem>[];
    for (final key in keys) {
      final item = await _resolve(key);
      if (item != null) items.add(item);
    }
    if (!ref.mounted || request != _request) return;
    state = items.isEmpty ? const ViewState.empty() : ViewState.success(items);
  }

  Future<ContinueItem?> _resolve(ContentKey key) async {
    try {
      switch (key.content) {
        case ProgressContent.article:
          final article = await ref
              .read(articleRepositoryProvider)
              .fetchArticle(key.id);
          return ContinueItem(
            key: key,
            title: article.title,
            eyebrow: article.displayReference,
          );
        case ProgressContent.learnModule:
          final module = await ref
              .read(learnRepositoryProvider)
              .fetchModule(key.id);
          return ContinueItem(
            key: key,
            title: module.title,
            eyebrow: module.displayPosition ?? 'Module',
          );
        case ProgressContent.quiz:
          return null;
      }
    } on AppError {
      return null; // not shown without its title
    } on Exception {
      return null; // a cancelled request: nobody is waiting
    }
  }
}
