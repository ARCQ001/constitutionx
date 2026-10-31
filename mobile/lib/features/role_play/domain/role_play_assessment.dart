/// A written Role Play decision, as the server assessed it — ADR 0018.
///
/// Every verdict, clause result and number is the server's: the deterministic
/// Rule Engine decides, and the app never computes one. A verdict that needs
/// clarification or falls outside reviewed coverage scores nothing, and a
/// written decision never advances the situation.
library;

import 'package:flutter/foundation.dart';

import '../../../shared/models/citation.dart';

enum DecisionVerdict {
  allowed,
  notAllowed,
  conditionsRequired,
  cannotDetermine;

  static DecisionVerdict? fromApi(String value) => switch (value) {
    'allowed' => allowed,
    'not_allowed' => notAllowed,
    'conditions_required' => conditionsRequired,
    'cannot_determine' => cannotDetermine,
    _ => null,
  };
}

enum ClauseResult {
  allowed,
  notAllowed,
  conditionsRequired,
  unresolved;

  static ClauseResult? fromApi(String value) => switch (value) {
    'allowed' => allowed,
    'not_allowed' => notAllowed,
    'conditions_required' => conditionsRequired,
    'unresolved' => unresolved,
    _ => null,
  };

  String get label => switch (this) {
    allowed => 'Allowed under this clause',
    notAllowed => 'Not allowed under this clause',
    conditionsRequired => 'Conditions or approvals required',
    unresolved => 'Not decided: facts missing',
  };
}

enum UndeterminedReason {
  missingFacts,
  outsideCoverage;

  static UndeterminedReason? fromApi(String? value) => switch (value) {
    'missing_facts' => missingFacts,
    'outside_coverage' => outsideCoverage,
    _ => null,
  };
}

enum NextAction {
  answerQuestions,
  chooseAnOption,
  reviseOrChoose;

  static NextAction? fromApi(String value) => switch (value) {
    'answer_questions' => answerQuestions,
    'choose_an_option' => chooseAnOption,
    'revise_or_choose' => reviseOrChoose,
    _ => null,
  };
}

/// One evaluated clause for an action the decision touches.
@immutable
class ClauseAssessment {
  const ClauseAssessment({
    required this.clause,
    required this.action,
    required this.result,
    required this.why,
    required this.conditions,
    required this.compliantAlternative,
    required this.questions,
    required this.citations,
  });

  final String clause;
  final String action;
  final ClauseResult result;

  /// The reviewed rule's paraphrase of the clause.
  final String why;
  final List<String> conditions;
  final String? compliantAlternative;
  final List<String> questions;
  final List<Citation> citations;
}

@immutable
class DecisionAssessment {
  const DecisionAssessment({
    required this.verdict,
    required this.label,
    required this.reason,
    required this.summary,
    required this.clauses,
    required this.outsideCoverage,
    required this.situationFacts,
    required this.conflicts,
    required this.assumptionsNotUsed,
    required this.questions,
    required this.modelExplanation,
    required this.learned,
    required this.scoreDelta,
    required this.nextAction,
    required this.nextActionText,
    required this.notice,
  });

  final DecisionVerdict verdict;
  final String label;
  final UndeterminedReason? reason;
  final String summary;
  final List<ClauseAssessment> clauses;
  final List<String> outsideCoverage;

  /// Reviewed facts the situation sets (used as given; never re-asked).
  final List<String> situationFacts;
  final List<String> conflicts;
  final List<String> assumptionsNotUsed;
  final List<String> questions;

  /// Gemini's plain wording, kept apart from the reviewed text.
  final String? modelExplanation;
  final List<String> learned;
  final int scoreDelta;
  final NextAction nextAction;
  final String nextActionText;

  /// Educational consequence only (worded by the server).
  final String notice;
}

/// A completed session's summary (computed by the server from its steps).
@immutable
class SessionSummary {
  const SessionSummary({
    required this.optionsByStatus,
    required this.writtenByVerdict,
    required this.educationalPoints,
    required this.learned,
  });

  final Map<String, int> optionsByStatus;
  final Map<String, int> writtenByVerdict;
  final int educationalPoints;
  final List<String> learned;
}
