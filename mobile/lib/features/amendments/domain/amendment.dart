/// Constitution Amendment Acts — a collection of their own, separate from the
/// 2026 consolidated text (migration 0014, proposed).
///
/// The enacted text and the Statement of Objects and Reasons are separate
/// fields: the statement explains the Bill and is never shown as part of the
/// Act. An assent date or a commencement appears only where the file prints
/// it.
library;

import '../../constitution/domain/constitution.dart' show Json;

T _field<T>(Json json, String name) {
  final value = json[name];
  if (value is T) return value;
  throw FormatException('"$name" is missing or has the wrong type');
}

T? _optional<T>(Json json, String name) {
  final value = json[name];
  if (value == null || value is T) return value as T?;
  throw FormatException('"$name" has the wrong type');
}

List<Json> _objects(Json json, String name) => [
  for (final item in _field<List<dynamic>>(json, name)) item as Json,
];

final class ActSummary {
  const ActSummary({
    required this.id,
    required this.number,
    required this.year,
    required this.title,
    required this.sections,
  });

  factory ActSummary.fromJson(Json json) => ActSummary(
    id: _field<String>(json, 'id'),
    number: _field<int>(json, 'number'),
    year: _field<int>(json, 'year'),
    title: _field<String>(json, 'title'),
    sections: _field<int>(json, 'sections'),
  );

  final String id;
  final int number;
  final int year;
  final String title;
  final int sections;

  /// "44th", "101st", "112th".
  String get ordinal {
    final teen = number % 100 >= 11 && number % 100 <= 13;
    final suffix = teen
        ? 'th'
        : switch (number % 10) {
            1 => 'st',
            2 => 'nd',
            3 => 'rd',
            _ => 'th',
          };
    return '$number$suffix';
  }
}

final class ProvisionLink {
  const ProvisionLink({
    required this.targetKey,
    required this.effect,
    required this.asPrinted,
  });

  factory ProvisionLink.fromJson(Json json) => ProvisionLink(
    targetKey: _field<String>(json, 'target_key'),
    effect: _field<String>(json, 'effect'),
    asPrinted: _field<String>(json, 'as_printed'),
  );

  final String targetKey;
  final String effect;
  final String asPrinted;

  /// "Article 31A", "Ninth Schedule", "Preamble".
  String get label {
    final (kind, ident) = switch (targetKey.split(':')) {
      [final k, final i] => (k, i),
      _ => (targetKey, ''),
    };
    return switch (kind) {
      'article' => 'Article $ident',
      'schedule' => '${ident[0].toUpperCase()}${ident.substring(1)} Schedule',
      'preamble' => 'Preamble',
      _ => targetKey,
    };
  }
}

final class ActSection {
  const ActSection({
    required this.id,
    required this.ordinal,
    required this.number,
    required this.heading,
    required this.text,
    required this.pdfPages,
    required this.provisions,
  });

  factory ActSection.fromJson(Json json) => ActSection(
    id: _field<String>(json, 'id'),
    ordinal: _field<int>(json, 'ordinal'),
    number: _field<String>(json, 'number'),
    heading: _optional<String>(json, 'heading'),
    text: _field<String>(json, 'text'),
    pdfPages: _field<List<dynamic>>(json, 'pdf_pages').cast<int>(),
    provisions: [
      for (final p in _objects(json, 'provisions')) ProvisionLink.fromJson(p),
    ],
  );

  final String id;
  final int ordinal;
  final String number;
  final String? heading;
  final String text;
  final List<int> pdfPages;
  final List<ProvisionLink> provisions;
}

final class ActSource {
  const ActSource({
    required this.authority,
    required this.url,
    required this.fileSha256,
    required this.filePages,
    required this.textMethod,
  });

  factory ActSource.fromJson(Json json) => ActSource(
    authority: _field<String>(json, 'authority'),
    url: _field<String>(json, 'url'),
    fileSha256: _field<String>(json, 'file_sha256'),
    filePages: _field<int>(json, 'file_pages'),
    textMethod: _field<String>(json, 'text_method'),
  );

  final String authority;
  final String url;
  final String fileSha256;
  final int filePages;

  /// `text_layer` or `ocr` (read from the page images and checked against
  /// them).
  final String textMethod;
}

final class ActNeighbour {
  const ActNeighbour({
    required this.id,
    required this.number,
    required this.title,
  });

  factory ActNeighbour.fromJson(Json json) => ActNeighbour(
    id: _field<String>(json, 'id'),
    number: _field<int>(json, 'number'),
    title: _field<String>(json, 'title'),
  );

  final String id;
  final int number;
  final String title;
}

final class ActDetail {
  const ActDetail({
    required this.summary,
    required this.longTitle,
    required this.enactedText,
    required this.textSha256,
    required this.objectsAndReasons,
    required this.assentDate,
    required this.commencement,
    required this.source,
    required this.sections,
    required this.previous,
    required this.next,
  });

  factory ActDetail.fromJson(Json json) {
    final sections = [
      for (final s in _objects(json, 'sections')) ActSection.fromJson(s),
    ];
    return ActDetail(
      summary: ActSummary(
        id: _field<String>(json, 'id'),
        number: _field<int>(json, 'number'),
        year: _field<int>(json, 'year'),
        title: _field<String>(json, 'title'),
        sections: sections.length,
      ),
      longTitle: _optional<String>(json, 'long_title'),
      enactedText: _field<String>(json, 'enacted_text'),
      textSha256: _field<String>(json, 'text_sha256'),
      objectsAndReasons: _optional<String>(json, 'objects_and_reasons'),
      assentDate: _optional<String>(json, 'assent_date'),
      commencement: _optional<String>(json, 'commencement'),
      source: ActSource.fromJson(_field<Json>(json, 'source')),
      sections: sections,
      previous: switch (json['previous']) {
        final Json n => ActNeighbour.fromJson(n),
        _ => null,
      },
      next: switch (json['next']) {
        final Json n => ActNeighbour.fromJson(n),
        _ => null,
      },
    );
  }

  final ActSummary summary;
  final String? longTitle;
  final String enactedText;
  final String textSha256;
  final String? objectsAndReasons;

  /// ISO date, only where the Act prints it.
  final String? assentDate;

  /// As printed in section 1, only where it prints one.
  final String? commencement;
  final ActSource source;
  final List<ActSection> sections;
  final ActNeighbour? previous;
  final ActNeighbour? next;
}

final class ActHit {
  const ActHit({
    required this.act,
    required this.match,
    required this.sectionNumber,
    required this.snippet,
  });

  factory ActHit.fromJson(Json json) => ActHit(
    act: ActSummary.fromJson(_field<Json>(json, 'act')),
    match: _field<String>(json, 'match'),
    sectionNumber: _optional<String>(json, 'section_number'),
    snippet: _optional<String>(json, 'snippet'),
  );

  final ActSummary act;

  /// `number`, `title` or `section`.
  final String match;
  final String? sectionNumber;
  final String? snippet;
}

List<ActSummary> actsFromJson(Json json) => [
  for (final a in _objects(json, 'acts')) ActSummary.fromJson(a),
];

List<ActHit> hitsFromJson(Json json) => [
  for (final h in _objects(json, 'hits')) ActHit.fromJson(h),
];
