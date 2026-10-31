// Captions and transcript over the API — REQ-VID-017/018, REQ-VID-033; transport scripted.
// Progress reports carry `sent_at`, which orders them on the server (no stale overwrite).

import 'dart:convert';

import 'package:constitutionx/features/visual_learning/data/remote_video_repository.dart';
import 'package:dio/dio.dart';
import 'package:flutter_test/flutter_test.dart';

import '../../../support/fake_api_adapter.dart';

void main() {
  late FakeApiAdapter api;
  late RemoteVideoRepository repo;

  setUp(() {
    api = FakeApiAdapter();
    repo = RemoteVideoRepository(Dio()..httpClientAdapter = api);
  });

  test('caption tracks and transcript segments are parsed', () async {
    api
      ..on(
        'GET',
        '/videos/v-1/captions',
        (_) => json(200, {
          'data': [
            {
              'language': 'en',
              'format': 'vtt',
              'url': 'http://127.0.0.1:8002/signed/en.vtt',
              'expires_at': '2026-10-19T10:00:00Z',
              'auto_generated': false,
            },
          ],
          'meta': <String, Object?>{},
        }),
      )
      ..on(
        'GET',
        '/videos/v-1/transcript',
        (_) => json(200, {
          'data': {
            'language': 'en',
            'auto_generated': false,
            'segments': [
              {
                'index': 0,
                'start_seconds': 0,
                'end_seconds': 9.5,
                'text': 'Fixture line one.',
              },
            ],
          },
          'meta': <String, Object?>{},
        }),
      );
    final tracks = await repo.captions('v-1');
    expect(tracks.single.language, 'en');
    final segments = await repo.transcript('v-1');
    expect(segments.single.end, const Duration(milliseconds: 9500));
    expect(segments.single.text, 'Fixture line one.');
  });

  test('a video without a transcript is an empty list, not an error', () async {
    api.on(
      'GET',
      '/videos/v-2/transcript',
      (_) => json(404, envelope('RESOURCE_NOT_FOUND')),
    );
    expect(await repo.transcript('v-2'), isEmpty);
  });

  test('a progress report carries a UTC sent_at and its own key', () async {
    api.on(
      'PUT',
      '/videos/v-1/progress',
      (_) => json(200, {
        'data': {
          'position_seconds': 12,
          'watched_seconds': 10,
          'max_position_seconds': 12,
          'completed': false,
        },
        'meta': <String, Object?>{},
      }),
    );
    final before = DateTime.now().toUtc();
    await repo.reportProgress(
      'v-1',
      positionSeconds: 12,
      watchedDeltaSeconds: 99,
    );
    final sent = api.requests.single;
    final body =
        (sent.data is String ? jsonDecode(sent.data as String) : sent.data)
            as Map<String, Object?>;
    expect(body['watched_delta_seconds'], 60); // clamped to the API's maximum
    final at = DateTime.parse(body['sent_at']! as String);
    expect(at.isUtc, isTrue);
    expect(at.isBefore(before.subtract(const Duration(seconds: 1))), isFalse);
    expect(sent.headers['Idempotency-Key'], isNotEmpty);
  });

  test(
    'reports in a playback session carry its token and increasing sequence',
    () async {
      api
        ..on(
          'POST',
          '/videos/v-1/playback',
          (_) => json(200, {
            'data': {
              'manifest_url': 'http://127.0.0.1:8002/x/master.m3u8',
              'expires_at': '2026-10-19T10:10:00Z',
              'resume_position_seconds': 0,
              'offer_resume': false,
              'playback_session': 'signed-token',
            },
            'meta': <String, Object?>{},
          }),
        )
        ..on(
          'PUT',
          '/videos/v-1/progress',
          (_) => json(200, {
            'data': {
              'position_seconds': 1,
              'watched_seconds': 1,
              'max_position_seconds': 1,
              'completed': false,
            },
            'meta': <String, Object?>{},
          }),
        );
      await repo.playback('v-1');
      await repo.reportProgress(
        'v-1',
        positionSeconds: 1,
        watchedDeltaSeconds: 1,
      );
      await repo.reportProgress(
        'v-1',
        positionSeconds: 2,
        watchedDeltaSeconds: 1,
      );
      final bodies = [
        for (final r in api.requests.where((r) => r.method == 'PUT'))
          (r.data is String ? jsonDecode(r.data as String) : r.data)
              as Map<String, Object?>,
      ];
      expect(bodies.map((b) => b['seq']), [1, 2]);
      expect(
        bodies.every((b) => b['playback_session'] == 'signed-token'),
        isTrue,
      );
    },
  );
}
