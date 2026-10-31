/// The written-decision wire contract — ADR 0018. Decoded strictly: a missing
/// key, a wrong type, or an unknown verdict, result, reason or next action
/// throws [FormatException], so nothing malformed is shown.
library;

import '../../../shared/models/citation_wire.dart';
import '../domain/role_play_assessment.dart';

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

int _int(Object? value) => switch (value) {
  final int n => n,
  _ => throw const FormatException('not an integer'),
};

List<String> _texts(Object? value) => [for (final t in _list(value)) _text(t)];

void _require(Map<String, Object?> map, List<String> keys) {
  for (final key in keys) {
    if (!map.containsKey(key)) throw FormatException('missing $key');
  }
}

T _one<T>(T? value) => value ?? (throw const FormatException('unknown value'));

ClauseAssessment _clause(Object? json) {
  final c = _object(json);
  _require(c, const [
    'clause',
    'action',
    'result',
    'why',
    'conditions',
    'compliant_alternative',
    'questions',
    'citations',
  ]);
  return ClauseAssessment(
    clause: _text(c['clause']),
    action: _text(c['action']),
    result: _one(ClauseResult.fromApi(_text(c['result']))),
    why: _text(c['why']),
    conditions: _texts(c['conditions']),
    compliantAlternative: _textOrNull(c['compliant_alternative']),
    questions: _texts(c['questions']),
    citations: [for (final x in _list(c['citations'])) citationFromJson(x)],
  );
}

/// An `assessment` object (also the history snapshot of a written step).
DecisionAssessment assessmentFromJson(Object? json) {
  final a = _object(json);
  _require(a, const [
    'verdict',
    'label',
    'reason',
    'summary',
    'clauses',
    'outside_coverage',
    'situation_facts',
    'conflicts',
    'assumptions_not_used',
    'questions',
    'model_explanation',
    'learned',
    'score_delta',
    'next_action',
    'next_action_text',
    'notice',
  ]);
  final reason = a['reason'];
  return DecisionAssessment(
    verdict: _one(DecisionVerdict.fromApi(_text(a['verdict']))),
    label: _text(a['label']),
    reason: reason == null
        ? null
        : _one(UndeterminedReason.fromApi(_text(reason))),
    summary: _text(a['summary']),
    clauses: [for (final c in _list(a['clauses'])) _clause(c)],
    outsideCoverage: _texts(a['outside_coverage']),
    situationFacts: [
      for (final f in _list(a['situation_facts']))
        _text(_object(f)['statement']),
    ],
    conflicts: _texts(a['conflicts']),
    assumptionsNotUsed: _texts(a['assumptions_not_used']),
    questions: _texts(a['questions']),
    modelExplanation: _textOrNull(a['model_explanation']),
    learned: _texts(a['learned']),
    scoreDelta: _int(a['score_delta']),
    nextAction: _one(NextAction.fromApi(_text(a['next_action']))),
    nextActionText: _text(a['next_action_text']),
    notice: _text(a['notice']),
  );
}

/// A completed session's `summary`, or null when absent.
SessionSummary? summaryFromJson(Object? json) {
  if (json == null) return null;
  final s = _object(json);
  _require(s, const [
    'options_by_status',
    'written_by_verdict',
    'educational_points',
    'learned',
  ]);
  Map<String, int> counts(Object? v) => {
    for (final e in _object(v).entries) e.key: _int(e.value),
  };
  return SessionSummary(
    optionsByStatus: counts(s['options_by_status']),
    writtenByVerdict: counts(s['written_by_verdict']),
    educationalPoints: _int(s['educational_points']),
    learned: _texts(s['learned']),
  );
}
