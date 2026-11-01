/// "Summarize with AI" — an explanation the server generates on request.
///
/// Never official text and never a reviewed explanation: the reader shows it in
/// its own labelled section. [unsummarisedClauses] lists clauses the model did
/// not cover, so none is silently dropped; [sourceNotices] are copied from the
/// source notes, not generated.
library;

import 'constitution.dart';

/// The languages a summary can be written in.
enum SummaryLanguage {
  english('en', 'English'),
  hindi('hi', 'हिन्दी'),
  hinglish('hinglish', 'Hinglish');

  const SummaryLanguage(this.code, this.label);

  final String code;
  final String label;

  static SummaryLanguage fromCode(String? code) => values.firstWhere(
    (l) => l.code == code,
    orElse: () => SummaryLanguage.english,
  );
}

class SummaryClause {
  const SummaryClause(this.ref, this.summary);

  final String ref;
  final String summary;
}

class ArticleSummary {
  const ArticleSummary({
    required this.articleNumber,
    required this.language,
    required this.label,
    required this.omitted,
    required this.meaning,
    required this.concerns,
    required this.conditions,
    required this.exceptions,
    required this.clauses,
    required this.unsummarisedClauses,
    required this.example,
    required this.sourceNotices,
    required this.textSha256,
    required this.cached,
  });

  factory ArticleSummary.fromJson(Json json) {
    List<String> strings(String key) => [
      for (final item in json[key] as List<dynamic>) item as String,
    ];
    return ArticleSummary(
      articleNumber: json['article_number'] as String,
      language: SummaryLanguage.fromCode(json['language'] as String?),
      label: json['label'] as String,
      omitted: json['omitted'] as bool,
      meaning: json['meaning'] as String,
      concerns: json['concerns'] as String?,
      conditions: strings('conditions'),
      exceptions: strings('exceptions'),
      clauses: [
        for (final c in json['clauses'] as List<dynamic>)
          SummaryClause((c as Json)['ref'] as String, c['summary'] as String),
      ],
      unsummarisedClauses: strings('unsummarised_clauses'),
      example: json['example'] as String?,
      sourceNotices: strings('source_notices'),
      textSha256: json['text_sha256'] as String,
      cached: json['cached'] as bool,
    );
  }

  final String articleNumber;
  final SummaryLanguage language;
  final String label;
  final bool omitted;
  final String meaning;
  final String? concerns;
  final List<String> conditions;
  final List<String> exceptions;
  final List<SummaryClause> clauses;
  final List<String> unsummarisedClauses;
  final String? example;
  final List<String> sourceNotices;
  final String textSha256;
  final bool cached;
}
