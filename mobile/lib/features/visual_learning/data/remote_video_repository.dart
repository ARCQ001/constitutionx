/// Videos over the API — section 9.7 (`/videos`), section 21 (REQ-VID-013, REQ-VID-033).
///
/// The playback URL is requested each time playback starts or its link expires; it is never
/// cached (REQ-VID-033). Each progress report carries its own `Idempotency-Key` and the
/// time it was created (`sent_at`), which the server uses to ignore stale reports.
library;

import 'package:dio/dio.dart';

import '../../../core/errors/app_error.dart';
import '../../../core/network/api_error_mapper.dart';
import '../../../core/network/idempotency.dart';
import '../domain/video.dart';
import 'server_clock.dart';

const videosPath = '/videos';

Map<String, Object?> _object(Object? value) => switch (value) {
  final Map<String, Object?> map => map,
  _ => throw const FormatException('expected an object'),
};

VideoProgress? _progress(Object? value) {
  if (value == null) return null;
  final p = _object(value);
  return VideoProgress(
    positionSeconds: p['position_seconds']! as int,
    watchedSeconds: p['watched_seconds']! as int,
    maxPositionSeconds: p['max_position_seconds']! as int,
    completed: p['completed']! as bool,
  );
}

VideoItem videoFromJson(Object? json) {
  final v = _object(json);
  return VideoItem(
    id: v['id']! as String,
    title: (v['title'] as String?) ?? 'Video',
    description: v['description'] as String?,
    durationSeconds: v['duration_seconds']! as int,
    hasCaptions: v['has_captions']! as bool,
    renditions: [
      for (final r in v['renditions']! as List<Object?>) r! as String,
    ],
    thumbnailUrl: v['thumbnail_url'] as String?,
    progress: _progress(v['progress']),
    label: v['label'] as String?,
  );
}

class RemoteVideoRepository {
  RemoteVideoRepository(this._dio, [ServerClock? clock])
    : clock = clock ?? ServerClock();

  final Dio _dio;

  /// Aligns progress stamps with the server's clock (see [ServerClock]).
  final ServerClock clock;

  /// The server-signed playback session per video and the last sequence number sent in it.
  /// A new playback (or an app restart) starts a new session; the server orders reports by
  /// (session, sequence), so a retry or late replay of an older report never applies.
  final _sessions = <String, (String, int)>{};

  Future<List<VideoItem>> videos() async {
    final body = await _call(() => _dio.get<Object?>(videosPath));
    return _decode(
      () => [
        for (final v in _object(body)['data']! as List<Object?>)
          videoFromJson(v),
      ],
    );
  }

  Future<VideoItem> video(String id) async {
    final body = await _call(() => _dio.get<Object?>('$videosPath/$id'));
    return _decode(() => videoFromJson(_object(body)['data']));
  }

  Future<Playback> playback(String id) async {
    final body = await _call(
      () => _dio.post<Object?>('$videosPath/$id/playback'),
    );
    return _decode(() {
      final p = _object(_object(body)['data']);
      if (p['playback_session'] case final String token) {
        _sessions[id] = (token, 0);
      }
      return Playback(
        manifestUrl: p['manifest_url']! as String,
        expiresAt: DateTime.parse(p['expires_at']! as String),
        resumePositionSeconds: p['resume_position_seconds']! as int,
        offerResume: p['offer_resume']! as bool,
      );
    });
  }

  Future<List<CaptionTrack>> captions(String id) async {
    final body = await _call(
      () => _dio.get<Object?>('$videosPath/$id/captions'),
    );
    return _decode(
      () => [
        for (final t in _object(body)['data']! as List<Object?>)
          CaptionTrack(
            language: _object(t)['language']! as String,
            url: _object(t)['url']! as String,
          ),
      ],
    );
  }

  /// The transcript, or an empty list when the video has none (404).
  Future<List<TranscriptSegment>> transcript(String id) async {
    final Object? body;
    try {
      body = await _call(() => _dio.get<Object?>('$videosPath/$id/transcript'));
    } on AppError catch (error) {
      if (error.code == AppErrorCode.notFound) return const [];
      rethrow;
    }
    Duration at(Object? seconds) =>
        Duration(milliseconds: ((seconds! as num) * 1000).round());
    return _decode(
      () => [
        for (final seg
            in _object(_object(body)['data'])['segments']! as List<Object?>)
          TranscriptSegment(
            index: _object(seg)['index']! as int,
            start: at(_object(seg)['start_seconds']),
            end: at(_object(seg)['end_seconds']),
            text: _object(seg)['text']! as String,
          ),
      ],
    );
  }

  Future<VideoProgress> reportProgress(
    String id, {
    required int positionSeconds,
    required int watchedDeltaSeconds,
  }) async {
    final session = _sessions[id];
    final next = session == null ? null : (session.$1, session.$2 + 1);
    if (next != null) _sessions[id] = next;
    final body = await _call(
      () => _dio.put<Object?>(
        '$videosPath/$id/progress',
        data: {
          if (next != null) 'playback_session': next.$1,
          if (next != null) 'seq': next.$2,
          'position_seconds': positionSeconds,
          'watched_delta_seconds': watchedDeltaSeconds.clamp(0, 60),
          // Orders reports on the server: a retry of this body, or a late older report,
          // can never overwrite newer progress.
          'sent_at': clock.stamp().toIso8601String(),
        },
        options: Options(headers: {idempotencyHeader: newIdempotencyKey()}),
      ),
    );
    return _decode(() => _progress(_object(body)['data'])!);
  }

  Future<Object?> _call(Future<Response<Object?>> Function() call) async {
    try {
      final response = await call();
      clock.observe(response.headers.value('date'));
      return response.data;
    } on DioException catch (error) {
      throw appErrorFor(error) ?? const AppError(AppErrorCode.offline);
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
}
