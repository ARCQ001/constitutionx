/// The whole Constitution as Learn reads it — ADR 0019 (proposed).
///
/// Plain immutable values decoded from the `/constitution` responses. Official
/// text, its layout and its provenance are kept apart from the explanation,
/// which is learning content with its own review state. `legalStatus` says only
/// what the edition prints (`omitted` or `text_printed`); it is never shown as a
/// claim that a provision operates today. Pages are PDF pages; [SourcePages]
/// carries a printed page number only for a page that prints one.
///
/// Decoding refuses anything that is not the contract with a
/// [FormatException], so nothing malformed is ever shown.
library;

typedef Json = Map<String, dynamic>;

T _field<T>(Json json, String key) {
  final value = json[key];
  if (value is T) return value;
  throw FormatException('field "$key" is not ${T.toString()}');
}

List<Json> _objects(Json json, String key) => [
  for (final item in _field<List<dynamic>>(json, key))
    if (item is Json) item else throw FormatException('"$key" item'),
];

/// The edition every text belongs to (`content_source`).
final class Edition {
  const Edition({
    required this.sourceId,
    required this.authority,
    required this.document,
    required this.version,
    required this.effectiveDate,
  });

  factory Edition.fromJson(Json json) => Edition(
    sourceId: _field<String>(json, 'source_id'),
    authority: _field<String>(json, 'authority'),
    document: _field<String>(json, 'document'),
    version: _field<String>(json, 'version'),
    effectiveDate: json['effective_date'] as String?,
  );

  final String sourceId;
  final String authority;
  final String document;
  final String version;
  final String? effectiveDate;

  /// "The Constitution of India — as on 1 May 2026".
  String get label {
    final date = DateTime.tryParse(version);
    if (date == null) return '$document — version $version';
    const months = [
      'January', 'February', 'March', 'April', 'May', 'June', 'July', //
      'August', 'September', 'October', 'November', 'December',
    ];
    return '$document — as on ${date.day} ${months[date.month - 1]} ${date.year}';
  }
}

/// What an item is in the printed structure.
enum ItemKind {
  preamble,
  part,
  chapter,
  subheading,
  article,
  schedule,
  schedulePart,
  appendix;

  static ItemKind parse(String wire) => switch (wire) {
    'preamble' => preamble,
    'part' => part,
    'chapter' => chapter,
    'subheading' => subheading,
    'article' => article,
    'schedule' => schedule,
    'schedule_part' => schedulePart,
    'appendix' => appendix,
    _ => throw FormatException('unknown kind "$wire"'),
  };

  String get wire => switch (this) {
    schedulePart => 'schedule_part',
    _ => name,
  };
}

/// A pointer to an Article or a unit: enough to show it and open it.
final class Crumb {
  const Crumb({
    required this.kind,
    required this.id,
    required this.key,
    required this.ident,
    required this.number,
    required this.title,
  });

  factory Crumb.fromJson(Json json) => Crumb(
    kind: ItemKind.parse(_field<String>(json, 'kind')),
    id: json['id'] as String?,
    key: _field<String>(json, 'key'),
    ident: _field<String>(json, 'ident'),
    number: json['number'] as String?,
    title: json['title'] as String?,
  );

  final ItemKind kind;
  final String? id;
  final String key;
  final String ident;
  final String? number;
  final String? title;

  /// "Article 21A", "Part III", "Seventh Schedule", "Preamble".
  String get reference => kind == ItemKind.article ? 'Article $ident' : ident;
}

final class OutlineItem {
  const OutlineItem({
    required this.crumb,
    required this.legalStatus,
    required this.depth,
    required this.hasText,
    required this.hasExplanation,
  });

  factory OutlineItem.fromJson(Json json) => OutlineItem(
    crumb: Crumb.fromJson(json),
    legalStatus: json['legal_status'] as String?,
    depth: _field<int>(json, 'depth'),
    hasText: _field<bool>(json, 'has_text'),
    hasExplanation: _field<bool>(json, 'has_explanation'),
  );

  final Crumb crumb;
  final String? legalStatus;
  final int depth;
  final bool hasText;
  final bool hasExplanation;

  bool get omitted => legalStatus == 'omitted';
}

final class Outline {
  const Outline({required this.edition, required this.items});

  factory Outline.fromJson(Json json) => Outline(
    edition: json['edition'] == null
        ? null
        : Edition.fromJson(_field<Json>(json, 'edition')),
    items: [
      for (final item in _objects(json, 'items')) OutlineItem.fromJson(item),
    ],
  );

  final Edition? edition;
  final List<OutlineItem> items;

  int get articleCount =>
      items.where((i) => i.crumb.kind == ItemKind.article).length;
}

final class SourcePages {
  const SourcePages({
    required this.first,
    required this.last,
    required this.printed,
  });

  factory SourcePages.fromJson(Json json) {
    final pdf = _field<List<dynamic>>(json, 'pdf').cast<int>();
    final printed = _field<Json>(json, 'printed_on_page');
    return SourcePages(
      first: pdf.first,
      last: pdf.last,
      printed: {
        for (final e in printed.entries) int.parse(e.key): e.value as int,
      },
    );
  }

  final int first;
  final int last;

  /// PDF page → the number that page prints. Only pages that print one.
  final Map<int, int> printed;

  /// "PDF page 42" or "PDF pages 42–43", plus "(printed page 11 on PDF 42)"
  /// only where a page prints its number. Never a calculated page.
  String get label {
    final pdf = first == last ? 'PDF page $first' : 'PDF pages $first–$last';
    if (printed.isEmpty) return pdf;
    final printedLabel = [
      for (final e in printed.entries)
        'printed page ${e.value} on PDF ${e.key}',
    ].join(', ');
    return '$pdf ($printedLabel)';
  }
}

final class SourceNotes {
  const SourceNotes({
    required this.omittedHeadings,
    required this.unanchoredNotes,
    required this.omissionEvidence,
    required this.visualCheck,
    this.sourceGaps = const [],
  });

  factory SourceNotes.fromJson(Json json) => SourceNotes(
    omittedHeadings: [
      for (final h in _objects(json, 'omitted_headings'))
        _field<String>(h, 'note'),
    ],
    unanchoredNotes: [
      for (final n in _objects(json, 'unanchored_notes'))
        _field<String>(n, 'note'),
    ],
    omissionEvidence: switch (json['omission_evidence']) {
      final Json evidence => _field<String>(evidence, 'note'),
      _ => null,
    },
    visualCheck: _field<List<dynamic>>(json, 'visual_check').cast<String>(),
    // absent from copies saved before source gaps were recorded
    sourceGaps: [
      if (json['source_gaps'] is List)
        for (final g in _objects(json, 'source_gaps')) SourceGap.fromJson(g),
    ],
  );

  final List<String> omittedHeadings;
  final List<String> unanchoredNotes;

  /// The source's own note recording an omission with no printed text.
  final String? omissionEvidence;

  /// Why the text is still being compared with the page image, if it is.
  final List<String> visualCheck;

  /// Words the edition leaves out, with the official publications that print
  /// them. Never part of the official text shown.
  final List<SourceGap> sourceGaps;
}

/// Another official publication that prints words the edition leaves out.
final class GapWitness {
  const GapWitness({
    required this.publication,
    required this.edition,
    required this.pdfPage,
    required this.text,
  });

  factory GapWitness.fromJson(Json json) => GapWitness(
    publication: _field<String>(json, 'publication'),
    edition: _field<String>(json, 'edition'),
    pdfPage: _field<int>(json, 'pdf_page'),
    text: _field<String>(json, 'text'),
  );

  final String publication;
  final String edition;
  final int pdfPage;
  final String text;
}

/// A source defect: the approved edition omits words at a page break.
final class SourceGap {
  const SourceGap({
    required this.pdfPages,
    required this.printedBefore,
    required this.printedAfter,
    required this.witnesses,
    required this.status,
    required this.note,
  });

  factory SourceGap.fromJson(Json json) => SourceGap(
    pdfPages: _field<List<dynamic>>(json, 'pdf_pages').cast<int>(),
    printedBefore: _field<String>(json, 'printed_before'),
    printedAfter: _field<String>(json, 'printed_after'),
    witnesses: [
      for (final w in _objects(json, 'witnesses')) GapWitness.fromJson(w),
    ],
    status: _field<String>(json, 'status'),
    note: _field<String>(json, 'note'),
  );

  final List<int> pdfPages;
  final String printedBefore;
  final String printedAfter;
  final List<GapWitness> witnesses;
  final String status;
  final String note;

  bool get awaitingReview => status == 'proposed_correction_awaiting_review';
  bool get keptAsPrinted => status == 'kept_as_printed';
}

/// One stretch of a structured paragraph: text, or alternatives the page
/// prints stacked ("swear in the name of God" over "solemnly affirm").
final class StructurePart {
  const StructurePart.text(String this.text) : choices = null;
  const StructurePart.choice(List<String> this.choices) : text = null;

  factory StructurePart.fromJson(Json json) => switch (json['choices']) {
    final List<dynamic> choices => StructurePart.choice(choices.cast<String>()),
    _ => StructurePart.text(_field<String>(json, 'text')),
  };

  final String? text;
  final List<String>? choices;
}

enum StructureRowKind { row, group, total }

final class StructureRow {
  const StructureRow({
    required this.kind,
    required this.cells,
    required this.pdfPage,
    required this.repeatedHeader,
  });

  factory StructureRow.fromJson(Json json) => StructureRow(
    kind: switch (_field<String>(json, 'kind')) {
      'group' => StructureRowKind.group,
      'total' => StructureRowKind.total,
      _ => StructureRowKind.row,
    },
    cells: _field<List<dynamic>>(json, 'cells').cast<String>(),
    pdfPage: _field<int>(json, 'pdf_page'),
    repeatedHeader: json['repeated_header'] as String?,
  );

  final StructureRowKind kind;
  final List<String> cells;

  /// Where the row begins in the source.
  final int pdfPage;

  /// The column header a new page repeats above this row.
  final String? repeatedHeader;
}

/// A block of a unit's reading layout.
sealed class StructureBlock {
  const StructureBlock();

  factory StructureBlock.fromJson(Json json) => switch (_field<String>(
    json,
    'type',
  )) {
    'heading' => StructureHeading(_field<String>(json, 'text')),
    'paragraph' => StructureParagraph(
      parts: [
        for (final s in _objects(json, 'segments')) StructurePart.fromJson(s),
      ],
      indent: _field<int>(json, 'indent'),
    ),
    'table' => StructureTable(
      columns: _field<List<dynamic>>(json, 'columns').cast<String>(),
      rows: [for (final r in _objects(json, 'rows')) StructureRow.fromJson(r)],
    ),
    final other => throw FormatException('unknown block type $other'),
  };
}

final class StructureHeading extends StructureBlock {
  const StructureHeading(this.text);
  final String text;
}

final class StructureParagraph extends StructureBlock {
  const StructureParagraph({required this.parts, required this.indent});
  final List<StructurePart> parts;
  final int indent;
}

final class StructureTable extends StructureBlock {
  const StructureTable({required this.columns, required this.rows});
  final List<String> columns;
  final List<StructureRow> rows;
}

/// The reading layout of a unit printed as an oath form, a table or a list,
/// beside its unchanged official text. Its words are exactly the official
/// text's words; [corrections] lists any word placed with the row it belongs
/// to rather than where the page prints it.
final class Structure {
  const Structure({required this.blocks, required this.corrections});

  factory Structure.fromJson(Json json) => Structure(
    blocks: [
      for (final b in _objects(json, 'blocks')) StructureBlock.fromJson(b),
    ],
    corrections: _field<List<dynamic>>(json, 'corrections').cast<String>(),
  );

  final List<StructureBlock> blocks;
  final List<String> corrections;
}

Structure? _structure(Json json) => switch (json['structure']) {
  final Json structure => Structure.fromJson(structure),
  _ => null,
};

/// One Article as the reader shows it.
final class ArticleReading {
  const ArticleReading({
    required this.id,
    required this.number,
    required this.title,
    required this.contentsTitle,
    required this.bodyTitle,
    required this.legalStatus,
    required this.officialText,
    required this.layout,
    required this.indents,
    required this.sourcePages,
    required this.notes,
    required this.location,
    required this.previous,
    required this.next,
    required this.related,
    this.structure,
    required this.hasExplanation,
    required this.sourceDocument,
    required this.sourceVersion,
  });

  factory ArticleReading.fromJson(Json json) {
    final source = _field<Json>(json, 'source');
    return ArticleReading(
      id: _field<String>(json, 'id'),
      number: _field<String>(json, 'number'),
      title: json['title'] as String?,
      contentsTitle: json['contents_title'] as String?,
      bodyTitle: json['body_title'] as String?,
      legalStatus: json['legal_status'] as String?,
      officialText: json['official_text'] as String?,
      layout: _field<String>(json, 'layout'),
      indents: (json['indents'] as List<dynamic>?)?.cast<int>(),
      structure: _structure(json),
      sourcePages: switch (json['source_pages']) {
        final Json pages => SourcePages.fromJson(pages),
        _ => null,
      },
      notes: switch (json['notes']) {
        final Json notes => SourceNotes.fromJson(notes),
        _ => null,
      },
      location: [for (final c in _objects(json, 'location')) Crumb.fromJson(c)],
      previous: switch (json['previous']) {
        final Json crumb => Crumb.fromJson(crumb),
        _ => null,
      },
      next: switch (json['next']) {
        final Json crumb => Crumb.fromJson(crumb),
        _ => null,
      },
      related: [
        for (final r in _objects(json, 'related'))
          Crumb.fromJson(_field<Json>(r, 'target')),
      ],
      hasExplanation: _field<bool>(json, 'has_explanation'),
      sourceDocument: _field<String>(source, 'document'),
      sourceVersion: _field<String>(source, 'version'),
    );
  }

  final String id;
  final String number;
  final String? title;
  final String? contentsTitle;
  final String? bodyTitle;
  final String? legalStatus;
  final String? officialText;
  final String layout;
  final List<int>? indents;

  /// The reading layout of an oath, table or list, beside the official text.
  final Structure? structure;
  final SourcePages? sourcePages;
  final SourceNotes? notes;
  final List<Crumb> location;
  final Crumb? previous;
  final Crumb? next;
  final List<Crumb> related;
  final bool hasExplanation;
  final String sourceDocument;
  final String sourceVersion;

  bool get omitted => legalStatus == 'omitted';

  /// The contents print a different title from the body (both are shown).
  bool get titlesDiffer {
    String norm(String? t) =>
        (t ?? '').replaceAll(RegExp(r'[^0-9A-Za-z]'), '').toLowerCase();
    return contentsTitle != null &&
        bodyTitle != null &&
        norm(contentsTitle) != norm(bodyTitle);
  }
}

/// A Part, Chapter, sub-heading, Schedule, Schedule part, Appendix or the Preamble.
final class UnitDetail {
  const UnitDetail({
    required this.crumb,
    required this.contentsTitle,
    required this.legalStatus,
    required this.officialText,
    required this.layout,
    required this.indents,
    required this.sourcePages,
    required this.notes,
    required this.location,
    required this.children,
    required this.previous,
    required this.next,
    required this.edition,
    this.structure,
    this.hasExplanation = false,
  });

  factory UnitDetail.fromJson(Json json) => UnitDetail(
    crumb: Crumb.fromJson({...json, 'number': null}),
    contentsTitle: json['contents_title'] as String?,
    legalStatus: _field<String>(json, 'legal_status'),
    officialText: json['official_text'] as String?,
    layout: _field<String>(json, 'layout'),
    indents: (json['indents'] as List<dynamic>?)?.cast<int>(),
    structure: _structure(json),
    hasExplanation: json['has_explanation'] == true,
    sourcePages: SourcePages.fromJson(_field<Json>(json, 'source_pages')),
    notes: SourceNotes.fromJson(_field<Json>(json, 'notes')),
    location: [for (final c in _objects(json, 'location')) Crumb.fromJson(c)],
    children: [for (final c in _objects(json, 'children')) Crumb.fromJson(c)],
    previous: switch (json['previous']) {
      final Json crumb => Crumb.fromJson(crumb),
      _ => null,
    },
    next: switch (json['next']) {
      final Json crumb => Crumb.fromJson(crumb),
      _ => null,
    },
    edition: Edition.fromJson(_field<Json>(json, 'edition')),
  );

  final Crumb crumb;
  final String? contentsTitle;
  final String legalStatus;
  final String? officialText;
  final String layout;
  final List<int>? indents;
  final Structure? structure;

  /// A reviewed explanation is served for this unit (the Preamble, a Schedule
  /// or a Schedule part).
  final bool hasExplanation;
  final SourcePages sourcePages;
  final SourceNotes notes;
  final List<Crumb> location;
  final List<Crumb> children;
  final Crumb? previous;
  final Crumb? next;
  final Edition edition;
}

/// A reviewed explanation: learning content, never official text. Of an
/// Article ([articleId]) or of the Preamble, a Schedule or a Schedule part
/// ([unitId]); a long Schedule explains its major sections in [sections].
final class Explanation {
  const Explanation({
    required this.articleId,
    this.unitId,
    this.sections = const [],
    required this.version,
    required this.goal,
    required this.explanation,
    required this.who,
    required this.conditions,
    required this.example,
    required this.connections,
    required this.recap,
  });

  factory Explanation.fromJson(Json json) {
    final body = _field<Json>(json, 'body');
    return Explanation(
      articleId: json['article_id'] as String? ?? '',
      unitId: json['unit_id'] as String?,
      sections: [
        if (body['sections'] is List)
          for (final s in _objects(body, 'sections'))
            (
              heading: _field<String>(s, 'heading'),
              explanation: _field<String>(s, 'explanation'),
            ),
      ],
      version: _field<int>(json, 'version'),
      goal: _field<String>(body, 'goal'),
      explanation: _field<String>(body, 'explanation'),
      who: _field<List<dynamic>>(body, 'who').cast<String>(),
      conditions: _field<List<dynamic>>(body, 'conditions').cast<String>(),
      example: body['example'] as String?,
      connections: [
        for (final c in _objects(body, 'connections'))
          (ref: _field<String>(c, 'ref'), why: _field<String>(c, 'why')),
      ],
      recap: _field<String>(body, 'recap'),
    );
  }

  final String articleId;
  final String? unitId;
  final List<({String heading, String explanation})> sections;
  final int version;
  final String goal;
  final String explanation;
  final List<String> who;
  final List<String> conditions;
  final String? example;
  final List<({String ref, String why})> connections;
  final String recap;
}

enum HitMatch { number, numberVariant, title, text }

final class SearchHit {
  const SearchHit({
    required this.target,
    required this.match,
    required this.snippet,
  });

  factory SearchHit.fromJson(Json json) => SearchHit(
    target: Crumb.fromJson(_field<Json>(json, 'target')),
    match: switch (_field<String>(json, 'match')) {
      'number' => HitMatch.number,
      'number_variant' => HitMatch.numberVariant,
      'title' => HitMatch.title,
      'text' => HitMatch.text,
      final other => throw FormatException('unknown match "$other"'),
    },
    snippet: json['snippet'] as String?,
  );

  final Crumb target;
  final HitMatch match;
  final String? snippet;
}

final class Bookmark {
  const Bookmark({required this.contentType, required this.target});

  factory Bookmark.fromJson(Json json) => Bookmark(
    contentType: _field<String>(json, 'content_type'),
    target: Crumb.fromJson(_field<Json>(json, 'target')),
  );

  /// `article` or `constitution_node` (the API term).
  final String contentType;
  final Crumb target;
}

/// The bookmark type for an item of [kind].
String bookmarkTypeFor(ItemKind kind) =>
    kind == ItemKind.article ? 'article' : 'constitution_node';
