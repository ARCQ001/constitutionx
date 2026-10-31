/// The Citation wire format — section 16.1 (REQ-CIT-001).
///
/// Decoded strictly: a missing key or a wrong type throws [FormatException],
/// so a malformed citation is never shown as a source. Unknown extra keys are
/// ignored. Shared by every surface that shows cited content (Role Play
/// outcomes now, AI Teacher answers next).
library;

import 'citation.dart';

String _text(Map<String, Object?> json, String key) => switch (json[key]) {
  final String text when text.isNotEmpty => text,
  _ => throw FormatException('bad $key'),
};

String? _textOrNull(Map<String, Object?> json, String key) =>
    json[key] == null ? null : _text(json, key);

Citation citationFromJson(Object? value) {
  final json = switch (value) {
    final Map<String, Object?> map => map,
    _ => throw const FormatException('not a citation'),
  };
  for (final key in const ['citation_id', 'chunk_id', 'source_id']) {
    if (!json.containsKey(key)) throw FormatException('missing $key');
  }
  final effective = _textOrNull(json, 'effective_date');
  return Citation(
    citationId: _text(json, 'citation_id'),
    chunkId: _text(json, 'chunk_id'),
    sourceId: _text(json, 'source_id'),
    document: _text(json, 'document'),
    authority: _text(json, 'authority'),
    version: _text(json, 'version'),
    article: _textOrNull(json, 'article'),
    part: _textOrNull(json, 'part'),
    clause: _textOrNull(json, 'clause'),
    page: switch (json['page']) {
      null => null,
      final int page when page >= 0 => page,
      _ => throw const FormatException('bad page'),
    },
    mediaId: _textOrNull(json, 'media_id'),
    startSeconds: switch (json['start_seconds']) {
      null => null,
      final num seconds when seconds >= 0 => seconds.toDouble(),
      _ => throw const FormatException('bad start_seconds'),
    },
    effectiveDate: effective == null
        ? null
        : DateTime.tryParse(effective) ??
              (throw const FormatException('bad effective_date')),
  );
}
