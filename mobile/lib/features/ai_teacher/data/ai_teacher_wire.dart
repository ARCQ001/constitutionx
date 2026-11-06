/// The AI Teacher wire contract — section 9.7 (spec v3.5), section 15, section 16.3.
///
/// Decoded strictly: a missing key, a wrong type or an unknown outcome throws
/// [FormatException]. An `answered` message without any source is malformed and is never
/// shown (REQ-CIT-004).
library;

import '../../../shared/models/citation_wire.dart';
import '../domain/ai_teacher.dart';

Map<String, Object?> _object(Object? value) => switch (value) {
  final Map<String, Object?> map => map,
  _ => throw const FormatException('not a JSON object'),
};

List<Object?> _list(Object? value) => switch (value) {
  final List<Object?> list => list,
  _ => throw const FormatException('not a JSON list'),
};

String _text(Object? value) => switch (value) {
  final String text => text,
  _ => throw const FormatException('not text'),
};

String? _textOrNull(Object? value) => value == null ? null : _text(value);

int? _intOrNull(Object? value) => switch (value) {
  null => null,
  final int n => n,
  _ => throw const FormatException('not an integer'),
};

AiAnswer _answer(Object? json) {
  final a = _object(json);
  return AiAnswer(
    text: _text(a['answer']),
    citations: [for (final c in _list(a['citations'])) citationFromJson(c)],
    documentCitations: [
      for (final c in _list(a['document_citations']))
        DocumentCitation(
          documentId: _text(_object(c)['document_id']),
          filename: _text(_object(c)['filename']),
          pageFrom: _intOrNull(_object(c)['page_from']) ?? 1,
          pageTo: _intOrNull(_object(c)['page_to']) ?? 1,
        ),
    ],
    followUps: [for (final q in _list(a['follow_up_questions'])) _text(q)],
  );
}

AiMessage messageFromJson(Object? json) {
  final m = _object(json);
  final outcomeText = _textOrNull(m['outcome']);
  final outcome = outcomeText == null
      ? null
      : AiOutcome.fromApi(outcomeText) ??
            (throw const FormatException('unknown outcome'));
  final answer = m['answer'] == null ? null : _answer(m['answer']);
  if (outcome == AiOutcome.answered &&
      (answer == null ||
          answer.citations.isEmpty && answer.documentCitations.isEmpty)) {
    throw const FormatException('an answer without sources');
  }
  return AiMessage(
    id: _text(m['id']),
    fromLearner: _text(m['role']) == 'user',
    content: _text(m['content']),
    outcome: outcome,
    answer: answer,
    notice: _textOrNull(m['notice']),
    unavailableDocumentIds: {
      for (final id in _list(m['unavailable_document_ids'] ?? const []))
        _text(id),
    },
    unavailableNote: _textOrNull(m['unavailable_note']),
  );
}

/// A `POST /ai-teacher/messages` envelope: the thread id and both messages.
(String, AiMessage, AiMessage) replyFromJson(Object? json) {
  final data = _object(_object(json)['data']);
  return (
    _text(data['thread_id']),
    messageFromJson(data['user_message']),
    messageFromJson(data['reply']),
  );
}

/// A `GET /ai-teacher/threads` envelope, newest first as the server sends it.
List<AiThreadItem> threadsFromJson(Object? json) => [
  for (final t in _list(_object(json)['data']))
    AiThreadItem(
      id: _text(_object(t)['id']),
      title: _textOrNull(_object(t)['title']),
      updatedAt: DateTime.parse(_text(_object(t)['updated_at'])),
    ),
];

/// A `GET /ai-teacher/threads/{id}` envelope.
AiThread threadFromJson(Object? json) {
  final data = _object(_object(json)['data']);
  return AiThread(
    id: _text(data['id']),
    messages: [for (final m in _list(data['messages'])) messageFromJson(m)],
  );
}

UserDocument documentFromJson(Object? json) {
  final d = _object(json);
  return UserDocument(
    id: _text(d['id']),
    filename: _text(d['filename']),
    status:
        DocumentStatus.fromApi(_text(d['status'])) ??
        (throw const FormatException('unknown status')),
    failureReason: _textOrNull(d['failure_reason']),
    pageCount: _intOrNull(d['page_count']),
    scannedPages: _intOrNull(d['scanned_pages']),
    ocrPages: _intOrNull(d['ocr_pages']),
    label: _text(d['label']),
  );
}

List<UserDocument> documentsFromJson(Object? json) => [
  for (final d in _list(_object(json)['data'])) documentFromJson(d),
];
