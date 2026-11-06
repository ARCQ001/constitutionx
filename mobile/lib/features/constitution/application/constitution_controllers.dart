/// Learn's Constitution screens' state — REQ-FE-003, ADR 0019.
///
/// One controller per screen, each a `ViewState` union. A read that the server
/// cannot answer falls back to the device copy (see the repository), and the
/// state says so. Nothing here records progress or awards XP: opening and
/// reading are not completing (the progress panel's explicit action is).
library;

import 'dart:async';

import 'package:dio/dio.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../../core/cache/database_provider.dart';
import '../../../core/errors/app_error.dart';
import '../../../core/network/api_client.dart';
import '../../../core/security/session_owner.dart';
import '../../../shared/models/view_state.dart';
import '../data/constitution_api.dart';
import '../data/constitution_repository.dart';
import '../data/constitution_store.dart';
import '../domain/article_summary.dart';
import '../domain/constitution.dart';

final constitutionStoreProvider = Provider<ConstitutionStore>(
  (ref) => ConstitutionStore(
    ref.watch(appDatabaseProvider),
    clock: ref.watch(localClockProvider),
  ),
);

final constitutionRepositoryProvider = Provider<ConstitutionRepository>(
  (ref) => ConstitutionRepository(
    ConstitutionApi(ref.watch(apiClientProvider)),
    ref.watch(constitutionStoreProvider),
  ),
);

/// Runs [load] into a ViewState, mapping failures to user-safe messages.
Future<ViewState<T>> _attempt<T>(Future<T> Function() load) async {
  try {
    return ViewState.success(await load());
  } on AppError catch (error) {
    return ViewState.error(
      message: error.message,
      retryable: error.isRetryable,
    );
  }
}

// --- outline -----------------------------------------------------------------------

final outlineControllerProvider =
    NotifierProvider<OutlineController, ViewState<Loaded<Outline>>>(
      OutlineController.new,
    );

class OutlineController extends Notifier<ViewState<Loaded<Outline>>> {
  CancelToken? _inFlight;

  @override
  ViewState<Loaded<Outline>> build() {
    ref.onDispose(() => _inFlight?.cancel());
    return const ViewState.initial();
  }

  Future<void> load() async {
    _inFlight?.cancel();
    final token = _inFlight = CancelToken();
    state = const ViewState.loading();
    try {
      final next = await _attempt(
        () => ref.read(constitutionRepositoryProvider).outline(cancel: token),
      );
      if (!ref.mounted || token.isCancelled) return;
      state = switch (next) {
        ViewSuccess(:final data) when data.value.items.isEmpty =>
          const ViewState.empty(),
        _ => next,
      };
    } on ConstitutionRequestCancelled {
      // superseded or disposed
    }
  }
}

// --- one unit and one Article --------------------------------------------------------

final unitControllerProvider = NotifierProvider.autoDispose
    .family<UnitController, ViewState<Loaded<UnitDetail>>, String>(
      UnitController.new,
    );

class UnitController extends Notifier<ViewState<Loaded<UnitDetail>>> {
  UnitController(this.id);

  final String id;
  CancelToken? _inFlight;

  @override
  ViewState<Loaded<UnitDetail>> build() {
    ref.onDispose(() => _inFlight?.cancel());
    return const ViewState.initial();
  }

  Future<void> load() async {
    _inFlight?.cancel();
    final token = _inFlight = CancelToken();
    state = const ViewState.loading();
    try {
      final next = await _attempt(
        () => ref.read(constitutionRepositoryProvider).unit(id, cancel: token),
      );
      if (ref.mounted && !token.isCancelled) state = next;
    } on ConstitutionRequestCancelled {
      // superseded or disposed
    }
  }
}

final readingControllerProvider = NotifierProvider.autoDispose
    .family<ReadingController, ViewState<Loaded<ArticleReading>>, String>(
      ReadingController.new,
    );

class ReadingController extends Notifier<ViewState<Loaded<ArticleReading>>> {
  ReadingController(this.id);

  final String id;
  CancelToken? _inFlight;

  @override
  ViewState<Loaded<ArticleReading>> build() {
    ref.onDispose(() => _inFlight?.cancel());
    return const ViewState.initial();
  }

  Future<void> load() async {
    _inFlight?.cancel();
    final token = _inFlight = CancelToken();
    state = const ViewState.loading();
    try {
      final next = await _attempt(
        () =>
            ref.read(constitutionRepositoryProvider).article(id, cancel: token),
      );
      if (ref.mounted && !token.isCancelled) state = next;
    } on ConstitutionRequestCancelled {
      // superseded or disposed
    }
  }
}

/// The reviewed explanation of an Article, or null when none is served yet.
final explanationProvider = FutureProvider.autoDispose
    .family<Loaded<Explanation>?, String>((ref, articleId) async {
      try {
        return await ref
            .read(constitutionRepositoryProvider)
            .explanation(articleId);
      } on AppError catch (error) {
        if (error.code == AppErrorCode.notFound) return null;
        rethrow;
      }
    });

/// The reviewed explanation of the Preamble, a Schedule or a Schedule part, or
/// null when none is served yet.
final unitExplanationProvider = FutureProvider.autoDispose
    .family<Loaded<Explanation>?, String>((ref, unitId) async {
      try {
        return await ref
            .read(constitutionRepositoryProvider)
            .unitExplanation(unitId);
      } on AppError catch (error) {
        if (error.code == AppErrorCode.notFound) return null;
        rethrow;
      }
    });

// --- search ---------------------------------------------------------------------------

final searchControllerProvider =
    NotifierProvider.autoDispose<SearchController, ViewState<List<SearchHit>>>(
      SearchController.new,
    );

class SearchController extends Notifier<ViewState<List<SearchHit>>> {
  Timer? _debounce;
  CancelToken? _inFlight;
  String _query = '';

  static const delay = Duration(milliseconds: 300);

  @override
  ViewState<List<SearchHit>> build() {
    ref.onDispose(() {
      _debounce?.cancel();
      _inFlight?.cancel();
    });
    return const ViewState.initial();
  }

  /// Searches [query] after a short pause in typing; an empty query clears.
  void update(String query) {
    _query = query.trim();
    _debounce?.cancel();
    if (_query.isEmpty) {
      _inFlight?.cancel();
      state = const ViewState.initial();
      return;
    }
    _debounce = Timer(delay, run);
  }

  Future<void> run() async {
    final query = _query;
    if (query.isEmpty) return;
    _inFlight?.cancel();
    final token = _inFlight = CancelToken();
    state = const ViewState.loading();
    try {
      final next = await _attempt(
        () => ref
            .read(constitutionRepositoryProvider)
            .search(query, cancel: token),
      );
      if (!ref.mounted || token.isCancelled || query != _query) return;
      state = switch (next) {
        ViewSuccess(:final data) when data.isEmpty => const ViewState.empty(),
        _ => next,
      };
    } on ConstitutionRequestCancelled {
      // superseded or disposed
    }
  }
}

// --- bookmarks ------------------------------------------------------------------------

final bookmarksControllerProvider =
    NotifierProvider<BookmarksController, ViewState<List<Bookmark>>>(
      BookmarksController.new,
    );

class BookmarksController extends Notifier<ViewState<List<Bookmark>>> {
  @override
  ViewState<List<Bookmark>> build() => const ViewState.initial();

  Future<void> load() async {
    state = const ViewState.loading();
    try {
      final next = await _attempt(
        () => ref.read(constitutionRepositoryProvider).bookmarks(),
      );
      if (!ref.mounted) return;
      state = switch (next) {
        ViewSuccess(:final data) when data.isEmpty => const ViewState.empty(),
        _ => next,
      };
    } on ConstitutionRequestCancelled {
      // disposed
    }
  }

  bool isBookmarked(String key) => switch (state) {
    ViewSuccess(:final data) => data.any((b) => b.target.key == key),
    _ => false,
  };

  /// Adds or removes [target]; throws [AppError] (offline included) so the
  /// screen can say the change did not happen.
  Future<void> toggle(Crumb target) async {
    final on = !isBookmarked(target.key);
    await ref.read(constitutionRepositoryProvider).setBookmark(target, on: on);
    await load();
  }
}

// --- reader preferences and position -----------------------------------------------------

const textScales = [0.9, 1.0, 1.15, 1.3, 1.5, 1.75];

final readerTextScaleProvider = NotifierProvider<ReaderTextScale, double>(
  ReaderTextScale.new,
);

class ReaderTextScale extends Notifier<double> {
  @override
  double build() {
    unawaited(_restore());
    return 1.0;
  }

  Future<void> _restore() async {
    final saved = await ref.read(constitutionStoreProvider).textScale();
    if (ref.mounted) state = saved;
  }

  Future<void> step(int direction) async {
    final at = textScales.indexWhere((s) => s >= state - 0.001);
    final index = ((at < 0 ? 1 : at) + direction).clamp(
      0,
      textScales.length - 1,
    );
    state = textScales[index];
    await ref.read(constitutionStoreProvider).setTextScale(state);
  }
}

/// "Continue reading": the signed-in user's latest place, if any.
final continueReadingProvider = FutureProvider.autoDispose<ReadingPosition?>((
  ref,
) async {
  final owner = ref.watch(sessionOwnerProvider)();
  if (owner == null) return null;
  return ref.read(constitutionStoreProvider).latest(owner);
});

/// Saves and restores the reading position of the signed-in user.
final readingPositionsProvider = Provider<ReadingPositions>(
  (ref) => ReadingPositions(
    ref.watch(constitutionStoreProvider),
    () => ref.read(sessionOwnerProvider)(),
  ),
);

class ReadingPositions {
  const ReadingPositions(this._store, this._owner);

  final ConstitutionStore _store;
  final String? Function() _owner;

  Future<double> offsetFor(String itemKey) async {
    final owner = _owner();
    if (owner == null) return 0;
    return (await _store.position(owner, itemKey))?.offset ?? 0;
  }

  Future<void> save(String itemKey, String label, double offset) async {
    final owner = _owner();
    if (owner == null) return;
    await _store.savePosition(
      owner,
      ReadingPosition(itemKey: itemKey, label: label, offset: offset),
    );
  }
}

/// Downloads everything served for offline reading; the state is the number
/// of Articles held on the device.
final offlineCopyProvider = NotifierProvider<OfflineCopy, ViewState<int>>(
  OfflineCopy.new,
);

class OfflineCopy extends Notifier<ViewState<int>> {
  @override
  ViewState<int> build() {
    unawaited(_count());
    return const ViewState.initial();
  }

  Future<void> _count() async {
    final count = await ref
        .read(constitutionRepositoryProvider)
        .offlineArticleCount();
    if (ref.mounted && state is ViewInitial<int>) {
      state = count == 0 ? const ViewState.empty() : ViewState.success(count);
    }
  }

  Future<void> download() async {
    state = const ViewState.loading();
    try {
      final next = await _attempt(
        () => ref.read(constitutionRepositoryProvider).downloadAll(),
      );
      if (ref.mounted) state = next;
    } on ConstitutionRequestCancelled {
      // disposed
    }
  }
}

// --- "Summarize with AI" ---------------------------------------------------------------

/// The language a summary is written in, chosen on the device.
final summaryLanguageProvider =
    NotifierProvider<SummaryLanguageSetting, SummaryLanguage>(
      SummaryLanguageSetting.new,
    );

class SummaryLanguageSetting extends Notifier<SummaryLanguage> {
  @override
  SummaryLanguage build() {
    unawaited(_restore());
    return SummaryLanguage.english;
  }

  Future<void> _restore() async {
    try {
      final saved = await ref.read(constitutionStoreProvider).summaryLanguage();
      if (ref.mounted && saved != null) state = SummaryLanguage.fromCode(saved);
    } on Object {
      // No device store (or it failed): keep English; the reader still works.
    }
  }

  Future<void> choose(SummaryLanguage language) async {
    state = language;
    try {
      await ref
          .read(constitutionStoreProvider)
          .setSummaryLanguage(language.code);
    } on Object {
      // Not remembered on this device; the choice still applies now.
    }
  }
}

sealed class SummaryState {
  const SummaryState();
}

/// Nothing asked yet: no AI call is made until the user taps.
class SummaryIdle extends SummaryState {
  const SummaryIdle();
}

class SummaryLoading extends SummaryState {
  const SummaryLoading(this.language);

  final SummaryLanguage language;
}

class SummaryReady extends SummaryState {
  const SummaryReady(this.summary);

  final ArticleSummary summary;
}

class SummaryFailed extends SummaryState {
  const SummaryFailed(this.error, this.language);

  final AppError error;
  final SummaryLanguage language;
}

/// One Article's summary. Kept while the app runs, so leaving and reopening
/// the Article shows it again without a second request; a tap while one is
/// being generated is ignored (the server also generates each one only once).
final articleSummaryProvider =
    NotifierProvider.family<ArticleSummaryController, SummaryState, String>(
      ArticleSummaryController.new,
    );

class ArticleSummaryController extends Notifier<SummaryState> {
  ArticleSummaryController(this.articleId);

  final String articleId;

  @override
  SummaryState build() => const SummaryIdle();

  Future<void> generate(SummaryLanguage language) async {
    if (state is SummaryLoading) return;
    if (state case SummaryReady(
      :final summary,
    ) when summary.language == language) {
      return;
    }
    state = SummaryLoading(language);
    try {
      final summary = await ref
          .read(constitutionRepositoryProvider)
          .summary(articleId, language);
      if (ref.mounted) state = SummaryReady(summary);
    } on AppError catch (error) {
      if (ref.mounted) state = SummaryFailed(error, language);
    } on ConstitutionRequestCancelled {
      if (ref.mounted) state = const SummaryIdle();
    }
  }
}
