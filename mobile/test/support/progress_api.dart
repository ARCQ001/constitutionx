// A scripted Progress API that behaves like the server where it matters:
// one record per Idempotency-Key (a repeat returns the original answer,
// marked replayed), progress that only moves forward, and XP from the
// approved first-completion values (Article 5, Learn module 20). It can be
// switched offline, or made to lose its answer after recording the event.

import 'dart:convert';

import 'package:dio/dio.dart';

import 'fake_api_adapter.dart';

class FakeProgressServer {
  /// Each key's original answer `data`.
  final records = <String, Map<String, Object?>>{};

  /// Every POST received, as (key, owner bearer, body).
  final received = <({String? key, Object? bearer, String body})>[];
  final status = <String, String>{};
  int xpTotal = 0;
  bool offline = false;

  /// Record the next event, then fail the connection: the answer is lost.
  bool loseNextAnswer = false;

  static const _xp = {'article': 5, 'learn_module': 20};

  void install(FakeApiAdapter api) {
    api
      ..on('POST', '/progress/events', _post)
      ..on('GET', '/progress', (_) => json(200, _page()))
      ..on('GET', '/gamification/summary', (_) => json(200, _summary()));
  }

  ResponseBody _post(RequestOptions request) {
    if (offline) offlineRoute(request);
    final key = request.headers['Idempotency-Key'] as String?;
    final body = request.data as String;
    received.add((
      key: key,
      bearer: request.headers['Authorization'],
      body: body,
    ));
    final existing = records[key];
    if (existing != null) {
      return json(200, {
        'data': existing,
        'meta': {'replayed': true},
      });
    }
    final event = jsonDecode(body) as Map<String, Object?>;
    final id = event['content_id']! as String;
    final type = event['content_type']! as String;
    final before = status[id];
    final completing = event['event_type'] == 'completed';
    final after = completing || before == 'completed'
        ? 'completed'
        : 'in_progress';
    final earned = completing && before != 'completed' ? _xp[type]! : 0;
    status[id] = after;
    xpTotal += earned;
    final data = {
      'content_type': type,
      'content_id': id,
      'status': after,
      'completed_at': after == 'completed' ? '2026-10-12T09:30:00Z' : null,
      'xp_awarded': earned,
      'xp_total': xpTotal,
      'streak_days': 1,
    };
    records[key!] = data;
    if (loseNextAnswer) {
      loseNextAnswer = false;
      offlineRoute(request);
    }
    return json(200, {
      'data': data,
      'meta': {'replayed': false},
    });
  }

  Map<String, Object?> _page() => {
    'data': [
      for (final MapEntry(:key, :value) in status.entries)
        {
          'content_type': key.startsWith('module') ? 'learn_module' : 'article',
          'content_id': key,
          'status': value,
          'score': null,
          'completed_at': value == 'completed' ? '2026-10-12T09:30:00Z' : null,
          'updated_at': '2026-10-12T09:30:00Z',
        },
    ],
    'meta': {
      'page': 1,
      'page_size': 100,
      'total': status.length,
      'has_next': false,
    },
  };

  Map<String, Object?> _summary() => {
    'data': {
      'xp_total': xpTotal,
      'streak_days': xpTotal > 0 ? 1 : 0,
      'last_activity_date': xpTotal > 0 ? '2026-10-12' : null,
    },
    'meta': <String, Object?>{},
  };
}

/// A connection that never reached the server.
Never offlineRoute(RequestOptions request) =>
    throw DioException.connectionError(
      requestOptions: request,
      reason: 'offline',
    );
