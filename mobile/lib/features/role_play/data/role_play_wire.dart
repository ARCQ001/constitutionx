/// The Role Play wire contract — section 9.2, section 19; ADR 0015.
///
/// Decoded strictly, like every other contract: a missing key, a wrong type or
/// an unknown status throws [FormatException], so nothing malformed is shown.
/// Unknown extra keys are ignored. A decision's step must carry at least one
/// citation (REQ-RP-006); one without is malformed.
library;

import '../../../shared/models/citation_wire.dart';
import '../domain/role_play.dart';
import 'role_play_assessment_wire.dart';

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

bool _bool(Object? value) => switch (value) {
  final bool flag => flag,
  _ => throw const FormatException('not a boolean'),
};

void _require(Map<String, Object?> map, List<String> keys) {
  for (final key in keys) {
    if (!map.containsKey(key)) throw FormatException('missing $key');
  }
}

RolePlayScenario _scenario(Object? json) {
  final item = _object(json);
  _require(item, const ['id', 'role_name', 'title', 'description']);
  return RolePlayScenario(
    id: _text(item['id']),
    roleName: _text(item['role_name']),
    title: _textOrNull(item['title']),
    description: _textOrNull(item['description']),
  );
}

/// A `GET /role-play/scenarios` envelope.
List<RolePlayScenario> scenariosFromJson(Object? json) => [
  for (final item in _list(_object(json)['data'])) _scenario(item),
];

RolePlayNode? _node(Object? json) {
  if (json == null) return null;
  final node = _object(json);
  _require(node, const ['id', 'situation', 'is_terminal', 'options']);
  return RolePlayNode(
    id: _text(node['id']),
    situation: _textOrNull(node['situation']),
    isTerminal: _bool(node['is_terminal']),
    options: [
      for (final option in _list(node['options']))
        RolePlayOption(
          id: _text(_object(option)['id']),
          title: _textOrNull(_object(option)['title']),
          action: _textOrNull(_object(option)['action']),
        ),
    ],
  );
}

RolePlayStep _step(Object? json) {
  final step = _object(json);
  _require(step, const ['id', 'status', 'citations', 'score_delta']);
  final status = _textOrNull(step['status']);
  return RolePlayStep(
    id: _text(step['id']),
    optionTitle: _textOrNull(step['option_title']),
    status: status == null
        ? null
        : OutcomeStatus.fromApi(status) ??
              (throw const FormatException('unknown status')),
    explanation: _textOrNull(step['explanation']),
    consequence: _textOrNull(step['consequence']),
    citations: [for (final c in _list(step['citations'])) citationFromJson(c)],
    scoreDelta: step['score_delta'] == null ? null : _int(step['score_delta']),
    isWritten: switch (step['kind']) {
      null || 'option' => false,
      'written' => true,
      _ => throw const FormatException('unknown step kind'),
    },
    assessment: step['assessment'] == null
        ? null
        : assessmentFromJson(step['assessment']),
  );
}

RolePlaySession _session(Object? json) {
  final data = _object(json);
  _require(data, const [
    'id',
    'scenario',
    'status',
    'session_score',
    'current_node',
    'steps',
    'notice',
    'score_meaning',
  ]);
  return RolePlaySession(
    id: _text(data['id']),
    scenario: _scenario(data['scenario']),
    status:
        SessionStatus.fromApi(_text(data['status'])) ??
        (throw const FormatException('unknown session status')),
    score: _int(data['session_score']),
    currentNode: _node(data['current_node']),
    steps: [for (final s in _list(data['steps'])) _step(s)],
    notice: _text(data['notice']),
    scoreMeaning: _text(data['score_meaning']),
    customDecisions: switch (data['custom_decisions']) {
      null => false,
      final bool flag => flag,
      _ => throw const FormatException('custom_decisions is not a boolean'),
    },
    summary: summaryFromJson(data['summary']),
  );
}

/// A `POST /role-play/sessions` or `GET /role-play/sessions/{id}` envelope.
RolePlaySession sessionFromJson(Object? json) =>
    _session(_object(json)['data']);

/// A `POST /role-play/sessions/{id}/decisions` envelope.
RolePlayDecision decisionFromJson(Object? json) {
  final body = _object(json);
  final data = _object(body['data']);
  _require(data, const ['step', 'session', 'xp_awarded']);
  final step = _step(data['step']);
  if (step.citations.isEmpty) {
    throw const FormatException('an outcome without citations');
  }
  final xp = _int(data['xp_awarded']);
  if (xp < 0) throw const FormatException('bad xp_awarded');
  return RolePlayDecision(
    step: step,
    session: _session(data['session']),
    xpAwarded: xp,
    replayed: _bool(_object(body['meta'])['replayed']),
  );
}

RoleAuthority _authority(Object? json) {
  final item = _object(json);
  _require(item, const ['title', 'description', 'article_refs']);
  return RoleAuthority(
    title: _text(item['title']),
    description: _text(item['description']),
    articleRefs: [for (final ref in _list(item['article_refs'])) _text(ref)],
    kind: _oneOf(item['kind'], _kinds),
    holder: _oneOf(item['holder'], _holders),
    requires: _textOrNull(item['requires']),
  );
}

const _kinds = {
  'power',
  'responsibility',
  'limit',
  'prohibited',
  'requires_approval',
  'who_holds',
};
const _holders = {
  'individual_office',
  'council_of_ministers',
  'president',
  'parliament',
  'constitution',
};

String? _oneOf(Object? value, Set<String> allowed) => switch (value) {
  null => null,
  final String s when allowed.contains(s) => s,
  _ => throw const FormatException('unexpected value'),
};

/// A `GET /role-play/roles` envelope.
List<RolePlayRole> rolesFromJson(Object? json) => [
  for (final raw in _list(_object(json)['data']))
    () {
      final role = _object(raw);
      _require(role, const [
        'id',
        'name',
        'description',
        'constitutional_basis',
        'powers',
        'limitations',
      ]);
      return RolePlayRole(
        id: _text(role['id']),
        name: _text(role['name']),
        description: _textOrNull(role['description']),
        constitutionalBasis: _textOrNull(role['constitutional_basis']),
        powers: [for (final p in _list(role['powers'])) _authority(p)],
        limitations: [
          for (final l in _list(role['limitations'])) _authority(l),
        ],
      );
    }(),
];

/// A `POST /role-play/sessions/{id}/custom-decisions` envelope (proposed).
RolePlayAssessed assessedFromJson(Object? json) {
  final body = _object(json);
  final data = _object(body['data']);
  _require(data, const ['assessment', 'session']);
  return RolePlayAssessed(
    assessment: data['assessment'] == null
        ? null
        : assessmentFromJson(data['assessment']),
    emergency: _textOrNull(data['emergency']),
    session: _session(data['session']),
    replayed:
        _object(body['meta'] ?? const <String, Object?>{})['replayed'] == true,
  );
}
