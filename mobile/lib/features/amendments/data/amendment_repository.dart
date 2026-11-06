/// Constitution Amendment Acts over HTTP, with the device copy when offline —
/// migration 0014 (proposed).
///
/// The server first; a successful answer is kept on the device (the same store
/// as the Constitution, under `act…` keys, labelled with its source). When the
/// server cannot be reached the device copy is returned, marked
/// [Loaded.fromDevice]. A server that does not serve Acts at all (404 on the
/// list) is reported as [ActsUnavailable], so the screen says so plainly
/// instead of showing an empty list. No call reaches an AI model.
library;

import 'package:dio/dio.dart';

import '../../../core/errors/app_error.dart';
import '../../../core/network/api_error_mapper.dart';
import '../../constitution/data/constitution_repository.dart';
import '../../constitution/data/constitution_store.dart';
import '../../constitution/domain/constitution.dart' show Json;
import '../domain/amendment.dart';

/// The server answers, but does not serve Amendment Acts (yet).
class ActsUnavailable implements Exception {
  const ActsUnavailable();
}

class AmendmentApi {
  const AmendmentApi(this._dio);

  final Dio _dio;

  Future<Json> _data(String path, {Map<String, Object?>? query}) async {
    final response = await _dio.get<Object?>(path, queryParameters: query);
    final body = response.data;
    if (body is Json && body['data'] is Json) return body['data'] as Json;
    throw const FormatException('not an envelope with an object');
  }

  Future<Json> acts() => _data('/amendment-acts');

  Future<Json> act(String id) =>
      _data('/amendment-acts/${Uri.encodeComponent(id)}');

  Future<Json> search(String query) =>
      _data('/amendment-acts/search', query: {'q': query});

  Future<Json> offline() => _data('/amendment-acts/offline');

  Future<List<Json>> bookmarks() async {
    final response = await _dio.get<Object?>('/amendment-acts/bookmarks');
    final body = response.data;
    if (body is Json && body['data'] is List) {
      return [for (final item in body['data'] as List) item as Json];
    }
    throw const FormatException('not an envelope with a list');
  }

  Future<void> addBookmark(String id) =>
      _dio.put<Object?>('/amendment-acts/${Uri.encodeComponent(id)}/bookmark');

  Future<void> removeBookmark(String id) => _dio.delete<Object?>(
    '/amendment-acts/${Uri.encodeComponent(id)}/bookmark',
  );
}

class AmendmentRepository {
  AmendmentRepository(this._api, this._store);

  final AmendmentApi _api;
  final ConstitutionStore _store;

  static const source = 'Constitution Amendment Acts (legislative.gov.in)';
  static const listKey = 'acts:list';
  static String actKey(String id) => 'act:$id';

  static bool _unreachable(AppError error) =>
      error.code == AppErrorCode.offline ||
      error.code == AppErrorCode.upstreamUnavailable;

  Future<Loaded<T>> _read<T>(
    String key,
    Future<Json> Function() fetch,
    T Function(Json) decode, {
    bool listing = false,
  }) async {
    try {
      final json = await fetch();
      final value = decode(json);
      await _store.save(key, json, edition: source);
      return Loaded(value);
    } on DioException catch (error) {
      final appError = appErrorFor(error);
      if (appError == null) rethrow;
      if (listing && appError.code == AppErrorCode.notFound) {
        throw const ActsUnavailable();
      }
      if (!_unreachable(appError)) throw appError;
      final copy = await _store.read(key);
      if (copy == null) throw appError;
      return Loaded(
        decode(copy.json),
        fromDevice: true,
        savedAt: copy.savedAt,
        edition: copy.edition,
      );
    }
  }

  Future<Loaded<List<ActSummary>>> acts() =>
      _read(listKey, _api.acts, actsFromJson, listing: true);

  Future<Loaded<ActDetail>> act(String id) =>
      _read(actKey(id), () => _api.act(id), ActDetail.fromJson);

  Future<List<ActHit>> search(String query) async {
    try {
      return hitsFromJson(await _api.search(query));
    } on DioException catch (error) {
      throw appErrorFor(error) ?? error;
    }
  }

  /// Every served Act, stored one by one so each opens offline. Returns how
  /// many were saved.
  Future<int> saveAllOffline() async {
    final Json pack;
    try {
      pack = await _api.offline();
    } on DioException catch (error) {
      throw appErrorFor(error) ?? error;
    }
    final acts = [for (final a in pack['acts'] as List) a as Json];
    await _store.saveAll({
      for (final a in acts) actKey(a['id'] as String): a,
      listKey: {
        'acts': [
          for (final a in acts)
            {
              'id': a['id'],
              'number': a['number'],
              'year': a['year'],
              'title': a['title'],
              'sections': (a['sections'] as List).length,
            },
        ],
      },
    }, edition: source);
    return acts.length;
  }

  Future<Set<String>> bookmarkedIds() async {
    try {
      final rows = await _api.bookmarks();
      return {for (final r in rows) (r['act'] as Json)['id'] as String};
    } on DioException catch (error) {
      throw appErrorFor(error) ?? error;
    }
  }

  Future<void> setBookmark(String id, {required bool on}) async {
    try {
      await (on ? _api.addBookmark(id) : _api.removeBookmark(id));
    } on DioException catch (error) {
      throw appErrorFor(error) ?? error;
    }
  }
}
