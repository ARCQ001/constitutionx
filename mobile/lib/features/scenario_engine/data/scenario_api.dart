/// Scenario Engine over the API — section 9.7 (`/scenarios`), section 18.2.
///
/// Decoded strictly; a malformed result is never shown. Every status comes from the
/// server's Rule Engine; the app never sets or changes one (REQ-SCN-007).
library;

import 'package:dio/dio.dart';
import 'package:flutter/foundation.dart';

import '../../../core/errors/app_error.dart';
import '../../../core/network/api_error_mapper.dart';
import '../../../shared/models/citation.dart';
import '../../../shared/models/citation_wire.dart';

@immutable
class ScenarioSummary {
  const ScenarioSummary({
    required this.id,
    required this.title,
    this.description,
    this.category,
    this.difficulty,
  });

  final String id;
  final String title;
  final String? description;

  /// The served topic key, e.g. `arrest_and_detention`.
  final String? category;

  /// beginner | intermediate | advanced, when the scenario states one.
  final String? difficulty;

  /// The topic as words: `arrest_and_detention` → "Arrest and detention".
  String? get topic {
    final c = category;
    if (c == null || c.isEmpty) return null;
    final words = c.replaceAll('_', ' ');
    return words[0].toUpperCase() + words.substring(1);
  }
}

@immutable
class ScenarioFact {
  const ScenarioFact(this.key, this.state, this.value);

  final String key;
  final String state; // provided | inferred | ambiguous | unknown
  final String? value;
}

@immutable
class ScenarioOption {
  const ScenarioOption({
    required this.title,
    required this.description,
    required this.status,
    required this.preconditions,
    required this.citations,
    this.ruleStatus,
    this.undeterminedReason,
    this.questions = const [],
  });

  final String title;
  final String description;
  final String status; // permitted | prohibited | conditional | unknown
  final List<String> preconditions;
  final List<Citation> citations;

  /// Optional extension (absent in older results): the deciding rule's own status.
  final String? ruleStatus;

  /// Optional extension: why an `unknown` action is undetermined —
  /// `missing_facts` or `outside_rule_set`; null when absent.
  final String? undeterminedReason;

  /// Optional extension: the questions for this action alone.
  final List<String> questions;
}

@immutable
class ScenarioAnalysis {
  const ScenarioAnalysis({
    this.emergency,
    this.summary,
    this.facts = const [],
    this.options = const [],
    this.questions = const [],
    this.provisions = const [],
    this.disclaimer,
    this.notice,
  });

  final String? emergency;
  final String? summary;
  final List<ScenarioFact> facts;
  final List<ScenarioOption> options;
  final List<String> questions;
  final List<(String, String, List<Citation>)> provisions;
  final String? disclaimer;
  final String? notice;
}

Map<String, Object?> _o(Object? v) => switch (v) {
  final Map<String, Object?> m => m,
  _ => throw const FormatException('not an object'),
};

List<Object?> _l(Object? v) => switch (v) {
  final List<Object?> l => l,
  _ => throw const FormatException('not a list'),
};

String _s(Object? v) => switch (v) {
  final String s => s,
  _ => throw const FormatException('not text'),
};

String? _sn(Object? v) => v == null ? null : _s(v);

ScenarioAnalysis analysisFromJson(Object? json) {
  final data = _o(_o(json)['data']);
  final notice = _sn(data['notice']);
  final emergency = _sn(data['emergency']);
  if (emergency != null) {
    return ScenarioAnalysis(emergency: emergency, notice: notice);
  }
  final r = _o(data['result']);
  const statuses = {'permitted', 'prohibited', 'conditional', 'unknown'};
  const ruleStatuses = {'permitted', 'prohibited', 'conditional'};
  const reasons = {'missing_facts', 'outside_rule_set'};
  String? oneOf(Object? v, Set<String> allowed) => switch (v) {
    null => null,
    final String s when allowed.contains(s) => s,
    _ => throw const FormatException('unexpected value'),
  };
  return ScenarioAnalysis(
    summary: _s(r['situation_summary']),
    facts: [
      for (final f in _l(r['facts']))
        ScenarioFact(
          _s(_o(f)['key']),
          _s(_o(f)['state']),
          _o(f)['value']?.toString(),
        ),
    ],
    options: [
      for (final o in _l(r['options']))
        ScenarioOption(
          title: _s(_o(o)['title']),
          description: _s(_o(o)['description']),
          status: statuses.contains(_o(o)['status'])
              ? _s(_o(o)['status'])
              : throw const FormatException('unknown status'),
          preconditions: [for (final p in _l(_o(o)['preconditions'])) _s(p)],
          citations: [
            for (final c in _l(_o(o)['citations'])) citationFromJson(c),
          ],
          ruleStatus: oneOf(_o(o)['rule_status'], ruleStatuses),
          undeterminedReason: oneOf(_o(o)['undetermined_reason'], reasons),
          questions: [
            for (final q in _l(_o(o)['questions'] ?? const <Object?>[])) _s(q),
          ],
        ),
    ],
    questions: [for (final q in _l(r['clarifying_questions'])) _s(q)],
    provisions: [
      for (final p in _l(r['applicable_provisions']))
        (
          _s(_o(p)['article']),
          _s(_o(p)['why']),
          [for (final c in _l(_o(p)['citations'])) citationFromJson(c)],
        ),
    ],
    disclaimer: _s(r['disclaimer']),
    notice: notice,
  );
}

class ScenarioApi {
  const ScenarioApi(this._dio);

  final Dio _dio;

  Future<List<ScenarioSummary>> list() async {
    final body = await _call(() => _dio.get<Object?>('/scenarios'));
    return _decode(
      () => [
        for (final s in _l(_o(body)['data']))
          ScenarioSummary(
            id: _s(_o(s)['id']),
            title: _sn(_o(s)['title']) ?? 'Scenario',
            description: _sn(_o(s)['description']),
            category: _sn(_o(s)['category']),
            difficulty: _sn(_o(s)['difficulty']),
          ),
      ],
    );
  }

  Future<List<String>> factQuestions(String id) async {
    final body = await _call(
      () => _dio.get<Object?>('/scenarios/${Uri.encodeComponent(id)}'),
    );
    return _decode(
      () => [for (final q in _l(_o(_o(body)['data'])['fact_questions'])) _s(q)],
    );
  }

  Future<ScenarioAnalysis> analyze(String id, String situation) async {
    final body = await _call(
      () => _dio.post<Object?>(
        '/scenarios/analyze',
        data: {'scenario_id': id, 'situation': situation},
        options: Options(receiveTimeout: const Duration(seconds: 55)),
      ),
    );
    return _decode(() => analysisFromJson(body));
  }

  Future<Object?> _call(Future<Response<Object?>> Function() call) async {
    try {
      return (await call()).data;
    } on DioException catch (error) {
      throw appErrorFor(error) ?? const AppError(AppErrorCode.offline);
    }
  }

  static T _decode<T>(T Function() parse) {
    try {
      return parse();
    } on FormatException {
      throw const AppError(AppErrorCode.internal);
    } on TypeError {
      throw const AppError(AppErrorCode.internal);
    }
  }
}
