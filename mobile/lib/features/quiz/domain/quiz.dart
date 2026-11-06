/// Quiz entities — section 22 (REQ-QZ-001, REQ-QZ-003, REQ-QZ-005); spec v3.4
/// REQ-QZ-006; ADR 0014.
///
/// Nothing before submission carries an answer: a question has its prompt and
/// options only (REQ-QZ-001). Grading is the server's alone (REQ-QZ-003); this
/// app never compares a choice with anything.
///
/// Only the types the server grades are modelled — `mcq`, `scenario` and
/// `true_false`. The matching, visual, video and role-play types are pending
/// in the specification, and the server serves no quiz containing them.
library;

import 'package:flutter/foundation.dart';

enum QuestionType {
  mcq('mcq'),
  scenario('scenario'),
  trueFalse('true_false');

  const QuestionType(this.apiTerm);

  final String apiTerm;

  /// Whether the user picks options (true) or answers true/false (false).
  bool get usesOptions => this != QuestionType.trueFalse;

  static QuestionType? fromApi(String term) =>
      values.where((t) => t.apiTerm == term).firstOrNull;
}

@immutable
class QuizSummary {
  const QuizSummary({
    required this.id,
    required this.title,
    required this.questionCount,
    this.topic,
    this.difficulty,
  });

  final String id;
  final String title;
  final int questionCount;
  final String? topic;
  final String? difficulty;
}

@immutable
class QuizPage {
  const QuizPage({
    required this.items,
    required this.page,
    required this.hasNext,
  });

  final List<QuizSummary> items;
  final int page;
  final bool hasNext;
}

@immutable
class QuestionOption {
  const QuestionOption({required this.id, required this.text});

  final String id;
  final String text;
}

@immutable
class QuizQuestion {
  const QuizQuestion({
    required this.id,
    required this.type,
    required this.prompt,
    required this.options,
  });

  final String id;
  final QuestionType type;
  final String prompt;

  /// Empty for a true/false question.
  final List<QuestionOption> options;
}

@immutable
class QuizDetail {
  const QuizDetail({
    required this.id,
    required this.title,
    required this.version,
    required this.questions,
    this.topic,
  });

  final String id;
  final String title;
  final String? topic;

  /// The digest the server checks on submission (409 if it changed).
  final String version;
  final List<QuizQuestion> questions;
}

/// What the user chose for one question.
sealed class Choice {
  const Choice();
}

final class OptionsChoice extends Choice {
  const OptionsChoice(this.optionIds);

  final Set<String> optionIds;

  @override
  bool operator ==(Object other) =>
      other is OptionsChoice && setEquals(other.optionIds, optionIds);

  @override
  int get hashCode => Object.hashAllUnordered(optionIds);
}

final class BooleanChoice extends Choice {
  const BooleanChoice(this.value);

  final bool value;

  @override
  bool operator ==(Object other) =>
      other is BooleanChoice && other.value == value;

  @override
  int get hashCode => value.hashCode;
}

/// One graded answer, as the server returned it after submission.
@immutable
class AnswerResult {
  const AnswerResult({
    required this.questionId,
    required this.isCorrect,
    this.given,
    this.correct,
    this.explanation,
  });

  final String questionId;
  final bool isCorrect;

  /// Null for an attempt recorded before attempt history existed.
  final Choice? given;
  final Choice? correct;
  final String? explanation;
}

/// A graded attempt (REQ-QZ-006).
@immutable
class QuizAttemptResult {
  const QuizAttemptResult({
    required this.attemptId,
    required this.quizId,
    required this.score,
    required this.correct,
    required this.total,
    required this.xpAwarded,
    required this.historyAvailable,
    required this.answers,
  });

  final String attemptId;
  final String quizId;

  /// A percentage, two places, from the server.
  final double score;
  final int correct;
  final int total;

  /// What this attempt earned when it was recorded.
  final int xpAwarded;

  /// False for an attempt recorded before its details were kept.
  final bool historyAvailable;
  final List<AnswerResult> answers;
}
