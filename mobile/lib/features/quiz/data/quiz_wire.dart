/// The Quiz wire contract — section 9.2, section 22; spec v3.4 REQ-QZ-006,
/// §11 `GivenAnswer`; ADR 0014.
///
/// Decoded strictly, as every other contract: a missing key, a wrong type or
/// an unknown question type throws [FormatException], so nothing malformed is
/// shown. Unknown extra keys are ignored. A served question never carries an
/// answer key; if one ever did, it would not be read.
library;

import 'dart:convert';

import '../domain/quiz.dart';

Map<String, Object?> _object(Object? value) => switch (value) {
  final Map<String, Object?> map => map,
  _ => throw const FormatException('not a JSON object'),
};

List<Object?> _list(Object? value) => switch (value) {
  final List<Object?> list => list,
  _ => throw const FormatException('not a JSON list'),
};

String _text(Object? value) => switch (value) {
  final String text when text.isNotEmpty => text,
  _ => throw const FormatException('not text'),
};

String? _textOrNull(Object? value) => value == null ? null : _text(value);

int _count(Object? value) => switch (value) {
  final int n when n >= 0 => n,
  _ => throw const FormatException('not a count'),
};

void _require(Map<String, Object?> map, List<String> keys) {
  for (final key in keys) {
    if (!map.containsKey(key)) throw FormatException('missing $key');
  }
}

QuizSummary _summary(Object? json) {
  final item = _object(json);
  _require(item, const [
    'id',
    'title',
    'topic',
    'difficulty',
    'question_count',
  ]);
  return QuizSummary(
    id: _text(item['id']),
    title: _text(item['title']),
    topic: _textOrNull(item['topic']),
    difficulty: _textOrNull(item['difficulty']),
    questionCount: _count(item['question_count']),
  );
}

/// A `GET /quizzes` page envelope.
QuizPage quizPageFromJson(Object? json) {
  final body = _object(json);
  final meta = _object(body['meta']);
  return QuizPage(
    items: [for (final item in _list(body['data'])) _summary(item)],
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

QuizQuestion _question(Object? json) {
  final item = _object(json);
  _require(item, const ['id', 'question_type', 'prompt', 'options']);
  final type =
      QuestionType.fromApi(_text(item['question_type'])) ??
      (throw const FormatException('unsupported question type'));
  final options = item['options'];
  return QuizQuestion(
    id: _text(item['id']),
    type: type,
    prompt: _text(item['prompt']),
    options: [
      if (type.usesOptions)
        for (final option in _list(options))
          QuestionOption(
            id: _text(_object(option)['id']),
            text: _text(_object(option)['text']),
          ),
    ],
  );
}

/// A `GET /quizzes/{id}` envelope.
QuizDetail quizDetailFromJson(Object? json) {
  final data = _object(_object(json)['data']);
  _require(data, const ['id', 'title', 'topic', 'version', 'questions']);
  final version = _text(data['version']);
  if (!RegExp(r'^[0-9a-f]{64}$').hasMatch(version)) {
    throw const FormatException('bad version');
  }
  final questions = [for (final q in _list(data['questions'])) _question(q)];
  if (questions.isEmpty) throw const FormatException('a quiz has no questions');
  return QuizDetail(
    id: _text(data['id']),
    title: _text(data['title']),
    topic: _textOrNull(data['topic']),
    version: version,
    questions: questions,
  );
}

Choice? _choiceOrNull(Object? value) => switch (value) {
  null => null,
  {'option_ids': final List<Object?> ids} => OptionsChoice({
    for (final id in ids) _text(id),
  }),
  {'boolean': final bool flag} => BooleanChoice(flag),
  _ => throw const FormatException('not a choice'),
};

/// A `POST /quizzes/{id}/attempts` answer: the graded attempt, and whether it
/// was the original request's result returned again.
(QuizAttemptResult, bool) attemptResultFromJson(Object? json) {
  final body = _object(json);
  final data = _object(body['data']);
  _require(data, const ['score', 'history_available', 'answers']);
  final replayed = switch (_object(body['meta'])['replayed']) {
    final bool value => value,
    _ => throw const FormatException('bad replayed'),
  };
  final score = switch (data['score']) {
    final num n when n >= 0 && n <= 100 => n.toDouble(),
    _ => throw const FormatException('bad score'),
  };
  final result = QuizAttemptResult(
    attemptId: _text(data['id']),
    quizId: _text(data['quiz_id']),
    score: score,
    correct: _count(data['correct']),
    total: _count(data['total']),
    xpAwarded: _count(data['xp_awarded']),
    historyAvailable: switch (data['history_available']) {
      final bool flag => flag,
      _ => throw const FormatException('bad history_available'),
    },
    answers: [
      for (final answer in _list(data['answers']))
        AnswerResult(
          questionId: _text(_object(answer)['question_id']),
          isCorrect: switch (_object(answer)['is_correct']) {
            final bool flag => flag,
            _ => throw const FormatException('bad is_correct'),
          },
          given: _choiceOrNull(_object(answer)['given_answer']),
          correct: _choiceOrNull(_object(answer)['correct_answer']),
          explanation: _textOrNull(_object(answer)['explanation']),
        ),
    ],
  );
  return (result, replayed);
}

/// The exact `POST /quizzes/{id}/attempts` body: [version] and one choice per
/// question, ordered by question id with option ids sorted, so the same
/// answers always make the same body. Built once per attempt and stored.
String submissionPayload(String version, Map<String, Choice> choices) {
  final ids = choices.keys.toList()..sort();
  return jsonEncode({
    'version': version,
    'answers': [
      for (final id in ids)
        switch (choices[id]!) {
          OptionsChoice(:final optionIds) => {
            'question_id': id,
            'option_ids': optionIds.toList()..sort(),
          },
          BooleanChoice(:final value) => {'question_id': id, 'boolean': value},
        },
    ],
  });
}

/// The choices a stored [payload] holds, to show a restored attempt's answers.
Map<String, Choice> choicesOf(String payload) {
  final answers = _list(_object(jsonDecode(payload))['answers']);
  return {
    for (final answer in answers)
      _text(_object(answer)['question_id']): _choiceOrNull({
        ..._object(answer)..remove('question_id'),
      })!,
  };
}
