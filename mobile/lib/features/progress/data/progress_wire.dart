/// The Progress and gamification wire contract — section 9.2, section 24;
/// spec v3.4 (REQ-API-014); ADR 0014.
///
/// Decoded strictly: every key the contract defines must be present with its
/// type, and constrained values are checked, or decoding throws
/// [FormatException] — nothing malformed is ever shown. Keys the contract does
/// not define are ignored, so an additive server change cannot break the app.
/// Written with Dart patterns rather than generated code: each shape is small.
library;

import 'dart:convert';

import '../domain/progress.dart';

final _timestamp = RegExp(r'^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$');
final _date = RegExp(r'^\d{4}-\d{2}-\d{2}$');

DateTime? _utcOrNull(Object? value) => switch (value) {
  null => null,
  final String text when _timestamp.hasMatch(text) => DateTime.parse(text),
  _ => throw const FormatException('not a UTC second-precision timestamp'),
};

DateTime _utc(Object? value) =>
    _utcOrNull(value) ?? (throw const FormatException('missing timestamp'));

DateTime? _dateOrNull(Object? value) => switch (value) {
  null => null,
  final String text when _date.hasMatch(text) => DateTime.utc(
    int.parse(text.substring(0, 4)),
    int.parse(text.substring(5, 7)),
    int.parse(text.substring(8, 10)),
  ),
  _ => throw const FormatException('not a date'),
};

int _count(Object? value) => switch (value) {
  final int n when n >= 0 => n,
  _ => throw const FormatException('not a non-negative integer'),
};

ContentKey _key(Object? type, Object? id) {
  final content = type is String ? ProgressContent.fromApi(type) : null;
  if (content == null || id is! String || id.isEmpty) {
    throw const FormatException('not a content reference');
  }
  return ContentKey(content, id);
}

ProgressStatus _status(Object? value) =>
    (value is String ? ProgressStatus.fromApi(value) : null) ??
    (throw const FormatException('not a progress status'));

double? _score(Object? value) => switch (value) {
  null => null,
  final num n when n >= 0 && n <= 100 => n.toDouble(),
  _ => throw const FormatException('not a percentage'),
};

Map<String, Object?> _object(Object? value) => switch (value) {
  final Map<String, Object?> map => map,
  _ => throw const FormatException('not a JSON object'),
};

/// A `GET /progress` item.
ProgressItem progressItemFromJson(Object? json) {
  final item = _object(json);
  for (final key in const [
    'content_type',
    'content_id',
    'status',
    'score',
    'completed_at',
    'updated_at',
  ]) {
    if (!item.containsKey(key)) throw FormatException('missing $key');
  }
  return ProgressItem(
    key: _key(item['content_type'], item['content_id']),
    status: _status(item['status']),
    score: _score(item['score']),
    completedAt: _utcOrNull(item['completed_at']),
    updatedAt: _utc(item['updated_at']),
  );
}

/// A `GET /progress` page envelope.
ProgressPage progressPageFromJson(Object? json) {
  final body = _object(json);
  final data = body['data'];
  final meta = _object(body['meta']);
  if (data is! List<Object?>) throw const FormatException('data not a list');
  return ProgressPage(
    items: [for (final item in data) progressItemFromJson(item)],
    page: switch (meta['page']) {
      final int page when page >= 1 => page,
      _ => throw const FormatException('bad page'),
    },
    hasNext: switch (meta['has_next']) {
      final bool next => next,
      _ => throw const FormatException('bad has_next'),
    },
  );
}

/// A `GET /gamification/summary` envelope.
GamificationSummary summaryFromJson(Object? json) {
  final data = _object(_object(json)['data']);
  if (!data.containsKey('last_activity_date')) {
    throw const FormatException('missing last_activity_date');
  }
  return GamificationSummary(
    xpTotal: _count(data['xp_total']),
    streakDays: _count(data['streak_days']),
    lastActivityDate: _dateOrNull(data['last_activity_date']),
  );
}

/// A `POST /progress/events` answer: the item after the event, what the event
/// earned, and whether this was a replay.
ProgressEventResult eventResultFromJson(Object? json) {
  final body = _object(json);
  final data = _object(body['data']);
  final replayed = switch (_object(body['meta'])['replayed']) {
    final bool value => value,
    _ => throw const FormatException('bad replayed'),
  };
  if (!data.containsKey('completed_at')) {
    throw const FormatException('missing completed_at');
  }
  _count(data['xp_total']); // checked, but never used for display (ADR 0014)
  _count(data['streak_days']);
  return ProgressEventResult(
    item: ProgressItem(
      key: _key(data['content_type'], data['content_id']),
      status: _status(data['status']),
      completedAt: _utcOrNull(data['completed_at']),
    ),
    xpAwarded: _count(data['xp_awarded']),
    replayed: replayed,
  );
}

/// The exact `POST /progress/events` body for one event (REQ-PRG-004, without
/// `user_id`; `properties` is `{}`, the only value the server accepts). Built
/// once, when the event is queued, and stored as it is.
String eventPayload({
  required String eventId,
  required ProgressEventType type,
  required ContentKey key,
  required DateTime occurredAt,
}) => jsonEncode({
  'event_id': eventId,
  'event_type': type.apiTerm,
  'module': key.content.module,
  'content_type': key.content.apiTerm,
  'content_id': key.id,
  'occurred_at': occurredAt.toUtc().toIso8601String(),
  'properties': <String, Object?>{},
});
