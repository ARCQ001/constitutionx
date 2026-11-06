/// The Constitution for Learn: the server first, the device copy when offline —
/// section 31, ADR 0019.
///
/// Every read asks the server. A successful answer is kept on the device under
/// its edition. When the server cannot be reached (offline, timeout or
/// unavailable) the device copy is returned instead, marked [Loaded.fromDevice]
/// with the time it was saved, so the screen can say so. An answer the server
/// gives — not found, session expired — is never papered over with a copy.
///
/// `downloadAll` fetches everything served in one request (one content read,
/// whatever the corpus size) and stores each item separately, so every screen
/// can open offline.
library;

import 'package:dio/dio.dart';

import '../../../core/errors/app_error.dart';
import '../../../core/network/api_error_mapper.dart';
import '../domain/article_summary.dart';
import '../domain/constitution.dart';
import 'constitution_api.dart';
import 'constitution_store.dart';

/// A cancelled request: no one is waiting for its answer.
class ConstitutionRequestCancelled implements Exception {
  const ConstitutionRequestCancelled();
}

class Loaded<T> {
  const Loaded(
    this.value, {
    this.fromDevice = false,
    this.savedAt,
    this.edition,
  });

  final T value;

  /// True when this is the device copy because the server could not be reached.
  final bool fromDevice;
  final DateTime? savedAt;

  /// The edition of the copy (the source version), when it came from the device.
  final String? edition;
}

class ConstitutionRepository {
  ConstitutionRepository(this._api, this._store);

  final ConstitutionApi _api;
  final ConstitutionStore _store;
  String _edition = 'unknown';

  static bool _unreachable(AppError error) =>
      error.code == AppErrorCode.offline ||
      error.code == AppErrorCode.upstreamUnavailable;

  Future<Loaded<T>> _read<T>(
    String key,
    Future<Json> Function() fetch,
    T Function(Json) decode,
  ) async {
    try {
      final json = await fetch();
      final value = _decode(() => decode(json));
      await _store.save(key, json, edition: _edition);
      return Loaded(value);
    } on DioException catch (error) {
      final appError = appErrorFor(error);
      if (appError == null) throw const ConstitutionRequestCancelled();
      if (!_unreachable(appError)) throw appError;
      final copy = await _store.read(key);
      if (copy == null) throw appError;
      return Loaded(
        _decode(() => decode(copy.json)),
        fromDevice: true,
        savedAt: copy.savedAt,
        edition: copy.edition,
      );
    }
  }

  static T _decode<T>(T Function() parse) {
    try {
      return parse();
    } on FormatException {
      throw const AppError(AppErrorCode.internal);
    } on TypeError {
      throw const AppError(AppErrorCode.internal);
    }
  }

  Future<Loaded<Outline>> outline({CancelToken? cancel}) async {
    final loaded = await _read(
      'outline',
      () => _api.outline(cancel: cancel),
      Outline.fromJson,
    );
    final edition = loaded.value.edition;
    if (edition != null) _edition = edition.version;
    return loaded;
  }

  Future<Loaded<UnitDetail>> unit(String id, {CancelToken? cancel}) => _read(
    'unit:$id',
    () => _api.unit(id, cancel: cancel),
    UnitDetail.fromJson,
  );

  Future<Loaded<ArticleReading>> article(String id, {CancelToken? cancel}) =>
      _read(
        'article:$id',
        () => _api.article(id, cancel: cancel),
        ArticleReading.fromJson,
      );

  Future<Loaded<Explanation>> explanation(
    String articleId, {
    CancelToken? cancel,
  }) => _read(
    'explanation:$articleId',
    () => _api.explanation(articleId, cancel: cancel),
    Explanation.fromJson,
  );

  Future<Loaded<Explanation>> unitExplanation(
    String unitId, {
    CancelToken? cancel,
  }) => _read(
    'unit-explanation:$unitId',
    () => _api.unitExplanation(unitId, cancel: cancel),
    Explanation.fromJson,
  );

  /// Search needs the server; offline, it says so (no stale results).
  Future<List<SearchHit>> search(String query, {CancelToken? cancel}) async {
    try {
      final json = await _api.search(query, cancel: cancel);
      return _decode(
        () => [
          for (final hit in json['hits'] as List<dynamic>)
            SearchHit.fromJson(hit as Json),
        ],
      );
    } on DioException catch (error) {
      throw appErrorFor(error) ?? const ConstitutionRequestCancelled();
    }
  }

  Future<List<Bookmark>> bookmarks() async {
    try {
      final items = await _api.bookmarks();
      return _decode(() => [for (final item in items) Bookmark.fromJson(item)]);
    } on DioException catch (error) {
      throw appErrorFor(error) ?? const ConstitutionRequestCancelled();
    }
  }

  Future<void> setBookmark(Crumb target, {required bool on}) async {
    final id = target.id;
    if (id == null) throw const AppError(AppErrorCode.notFound);
    try {
      final type = bookmarkTypeFor(target.kind);
      await (on ? _api.addBookmark(type, id) : _api.removeBookmark(type, id));
    } on DioException catch (error) {
      throw appErrorFor(error) ?? const ConstitutionRequestCancelled();
    }
  }

  /// Fetches everything served and keeps it on the device. Returns how many
  /// Articles are now readable offline.
  Future<int> downloadAll() async {
    final Json pack;
    try {
      pack = await _api.offlinePack();
    } on DioException catch (error) {
      throw appErrorFor(error) ?? const ConstitutionRequestCancelled();
    }
    final outlineJson = pack['outline'] as Json;
    final outline = _decode(() => Outline.fromJson(outlineJson));
    final edition = outline.edition?.version ?? 'unknown';
    final documents = <String, Json>{'outline': outlineJson};
    for (final article in pack['articles'] as List<dynamic>) {
      final json = article as Json;
      documents['article:${json['id']}'] = json;
    }
    for (final unit in pack['units'] as List<dynamic>) {
      final json = unit as Json;
      documents['unit:${json['id']}'] = json;
    }
    for (final explanation in pack['explanations'] as List<dynamic>) {
      final json = explanation as Json;
      documents['explanation:${json['article_id']}'] = json;
    }
    for (final explanation
        in pack['unit_explanations'] as List<dynamic>? ?? []) {
      final json = explanation as Json;
      documents['unit-explanation:${json['unit_id']}'] = json;
    }
    await _store.saveAll(documents, edition: edition);
    _edition = edition;
    return _store.countArticles();
  }

  /// Asks the server for an AI summary; never read from or saved to the device.
  Future<ArticleSummary> summary(
    String articleId,
    SummaryLanguage language,
  ) async {
    try {
      final json = await _api.summary(articleId, language.code);
      return _decode(() => ArticleSummary.fromJson(json));
    } on DioException catch (error) {
      throw appErrorFor(error) ?? const ConstitutionRequestCancelled();
    }
  }

  Future<int> offlineArticleCount() => _store.countArticles();
}
