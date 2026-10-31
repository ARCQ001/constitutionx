/// The Constitution's sections as cards — Learn, ADR 0019.
///
/// The hub lists the Preamble and four sections (the Constitution's Parts, the
/// Schedules, the Appendices and the Amendment Acts); each section is a
/// searchable list of cards in printed order: a numbered badge, the reference,
/// the title and what it contains. Only what the server serves appears, so a
/// section fills in as its text is reviewed and verified.
library;

import 'package:flutter/material.dart';
import 'package:go_router/go_router.dart';

import '../../../core/routing/app_router.dart';
import '../../../core/theme/app_colors.dart';
import '../../../core/theme/app_spacing.dart';
import '../../../shared/components/app_empty_state.dart';
import '../domain/constitution.dart';
import 'constitution_widgets.dart';
import 'reading_chrome.dart';

/// The four sections of the hub, each with its own list screen.
enum ConstitutionSection {
  parts('parts', 'Constitution', 'Preamble, Parts and Articles'),
  schedules('schedules', 'Schedules', 'Schedules'),
  appendices('appendices', 'Appendices', 'Constitution Appendices'),
  amendments(
    'amendments',
    'Constitution Amendments',
    'Constitution (Amendment) Acts',
  );

  const ConstitutionSection(this.path, this.title, this.subtitle);

  final String path;
  final String title;
  final String subtitle;

  static ConstitutionSection parse(String path) =>
      values.firstWhere((s) => s.path == path, orElse: () => parts);

  ItemKind? get kind => switch (this) {
    parts => ItemKind.part,
    schedules => ItemKind.schedule,
    appendices => ItemKind.appendix,
    amendments => null,
  };

  IconData get icon => switch (this) {
    parts => Icons.event_note_outlined,
    schedules => Icons.checklist_rtl_outlined,
    appendices => Icons.create_new_folder_outlined,
    amendments => Icons.edit_note_outlined,
  };
}

/// One top-level item of a section and what it contains, counted from records.
class SectionEntry {
  const SectionEntry({required this.item, required this.below});

  final OutlineItem item;

  /// Everything below it in printed order.
  final List<OutlineItem> below;

  Iterable<OutlineItem> _of(ItemKind kind) =>
      below.where((i) => i.crumb.kind == kind);

  List<Crumb> get articles => [for (final i in _of(ItemKind.article)) i.crumb];

  /// "I" for Part I, the Seventh Schedule or Appendix I.
  String get badge {
    final ident = item.crumb.ident;
    return switch (item.crumb.kind) {
      ItemKind.part => ident.replaceFirst('Part ', ''),
      ItemKind.appendix => ident.replaceFirst('Appendix ', ''),
      ItemKind.schedule => _scheduleNumber(ident) ?? ident,
      _ => ident,
    };
  }

  /// "Part I", "Schedule VII", "Appendix I".
  String get label => switch (item.crumb.kind) {
    ItemKind.schedule => 'Schedule $badge',
    _ => item.crumb.ident,
  };

  String get title {
    final title = item.crumb.title;
    return (title == null || title.isEmpty ? item.crumb.ident : title)
        .toUpperCase();
  }

  /// What it holds, each kind named for what it is: "4 Articles, 1 omitted ·
  /// Articles 1-4", "3 Chapters · 19 Articles", "2 parts".
  String? get contents {
    String n(int count, String one, String many) =>
        '$count ${count == 1 ? one : many}';
    final articles = _of(ItemKind.article).toList();
    final omitted = articles.where((a) => a.omitted).length;
    final chapters = _of(ItemKind.chapter).length;
    final headings = _of(ItemKind.subheading).length;
    final parts = _of(ItemKind.schedulePart).length;
    final pieces = [
      if (chapters > 0) n(chapters, 'Chapter', 'Chapters'),
      if (headings > 0) n(headings, 'heading', 'headings'),
      if (articles.isNotEmpty)
        [
          n(articles.length - omitted, 'Article', 'Articles'),
          if (omitted > 0) '$omitted omitted',
        ].join(', '),
      if (articles.isNotEmpty)
        articles.length == 1
            ? 'Article ${articles.first.crumb.ident}'
            : 'Articles ${articles.first.crumb.ident}-${articles.last.crumb.ident}',
      if (parts > 0) n(parts, 'part', 'parts'),
    ];
    return pieces.isEmpty ? null : pieces.join(' · ');
  }

  bool matches(String query) {
    final q = query.trim().toLowerCase();
    if (q.isEmpty) return true;
    final crumb = item.crumb;
    return [
          crumb.ident,
          crumb.title ?? '',
          label,
          badge,
        ].any((s) => s.toLowerCase().contains(q)) ||
        articles.any(
          (a) =>
              a.ident.toLowerCase() == q ||
              'article ${a.ident}'.toLowerCase() == q,
        );
  }

  static const _ordinals = [
    'First',
    'Second',
    'Third',
    'Fourth',
    'Fifth',
    'Sixth',
    'Seventh',
    'Eighth',
    'Ninth',
    'Tenth',
    'Eleventh',
    'Twelfth',
  ];
  static const _romans = [
    'I',
    'II',
    'III',
    'IV',
    'V',
    'VI',
    'VII',
    'VIII',
    'IX',
    'X',
    'XI',
    'XII',
  ];

  static String? _scheduleNumber(String ident) {
    final index = _ordinals.indexOf(ident.split(' ').first);
    return index < 0 ? null : _romans[index];
  }
}

/// The top-level items of [section] in printed order, each with its contents.
List<SectionEntry> sectionEntries(
  Outline outline,
  ConstitutionSection section,
) {
  final kind = section.kind;
  if (kind == null) return const [];
  final items = outline.items;
  final entries = <SectionEntry>[];
  for (var i = 0; i < items.length; i++) {
    final item = items[i];
    if (item.depth != 0 || item.crumb.kind != kind) continue;
    final below = <OutlineItem>[];
    for (final next in items.skip(i + 1)) {
      if (next.depth <= item.depth) break;
      below.add(next);
    }
    entries.add(SectionEntry(item: item, below: below));
  }
  return entries;
}

/// A soft background and a strong foreground for the [index]-th badge.
(Color, Color) badgeColors(BuildContext context, int index) {
  const hues = [
    Color(0xFF2F5D8A),
    Color(0xFF9A6B12),
    Color(0xFFA23B3B),
    Color(0xFF3D7A4E),
    Color(0xFF2E7D74),
    Color(0xFF6B4C9A),
    Color(0xFFB0602F),
    Color(0xFF52606D),
  ];
  final hue = hues[index % hues.length];
  final dark = Theme.of(context).brightness == Brightness.dark;
  return (
    hue.withValues(alpha: dark ? 0.28 : 0.14),
    dark ? Color.lerp(hue, Colors.white, 0.45)! : hue,
  );
}

class SectionCard extends StatelessWidget {
  const SectionCard({required this.entry, required this.index, super.key});

  final SectionEntry entry;
  final int index;

  @override
  Widget build(BuildContext context) {
    final colors = AppColors.of(context);
    final theme = Theme.of(context).textTheme;
    final (tint, ink) = badgeColors(context, index);
    final contents = entry.contents;
    final stacked = MediaQuery.textScalerOf(context).scale(1) > 1.5;
    final Widget badge = Container(
      width: 56,
      height: 56,
      alignment: Alignment.center,
      decoration: BoxDecoration(
        color: tint,
        borderRadius: BorderRadius.circular(12),
      ),
      child: FittedBox(
        fit: BoxFit.scaleDown,
        child: Padding(
          padding: const EdgeInsets.symmetric(horizontal: 4),
          child: Text(
            entry.badge,
            style: theme.titleMedium?.copyWith(color: ink),
          ),
        ),
      ),
    );
    final Widget words = Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        Text(
          entry.label,
          style: theme.labelMedium?.copyWith(color: colors.onSurfaceVariant),
        ),
        const SizedBox(height: 2),
        Text(
          entry.title,
          style: theme.titleSmall?.copyWith(letterSpacing: 0.6),
        ),
        if (contents != null) ...[
          const SizedBox(height: 2),
          Text(
            contents,
            style: theme.bodySmall?.copyWith(
              color: colors.onSurfaceVariant,
              letterSpacing: 0.4,
            ),
          ),
        ],
      ],
    );
    return Padding(
      padding: const EdgeInsets.symmetric(
        horizontal: AppSpacing.md,
        vertical: AppSpacing.xs,
      ),
      child: Semantics(
        button: true,
        label: [
          entry.label,
          entry.item.crumb.title ?? '',
          ?contents,
          if (entry.item.omitted) 'omitted in this edition',
        ].where((s) => s.isNotEmpty).join(', '),
        excludeSemantics: true,
        child: Material(
          color: ReadingPalette.of(context).card,
          shape: RoundedRectangleBorder(
            borderRadius: BorderRadius.circular(20),
            side: BorderSide(color: ReadingPalette.of(context).border),
          ),
          clipBehavior: Clip.antiAlias,
          child: InkWell(
            onTap: () => openCrumb(context, entry.item.crumb),
            child: Padding(
              padding: const EdgeInsets.all(AppSpacing.md),
              // with large text the badge goes above the words, so a long
              // printed title gets the card's full width and no word breaks
              child: stacked
                  ? Column(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: [
                        Row(
                          children: [
                            badge,
                            const Spacer(),
                            if (entry.item.omitted) const OmittedChip(),
                            Icon(
                              Icons.chevron_right,
                              color: colors.onSurfaceVariant,
                            ),
                          ],
                        ),
                        const SizedBox(height: AppSpacing.sm),
                        words,
                      ],
                    )
                  : Row(
                      children: [
                        badge,
                        const SizedBox(width: AppSpacing.md),
                        Expanded(child: words),
                        if (entry.item.omitted) const OmittedChip(),
                        Icon(
                          Icons.chevron_right,
                          color: colors.onSurfaceVariant,
                        ),
                      ],
                    ),
            ),
          ),
        ),
      ),
    );
  }
}

/// A rounded search field that filters the list it sits above.
class SectionSearchField extends StatelessWidget {
  const SectionSearchField({
    required this.hint,
    required this.onChanged,
    super.key,
  });

  final String hint;
  final ValueChanged<String> onChanged;

  @override
  Widget build(BuildContext context) {
    final border = OutlineInputBorder(
      borderRadius: BorderRadius.circular(20),
      borderSide: BorderSide(color: ReadingPalette.of(context).border),
    );
    return Padding(
      padding: const EdgeInsets.fromLTRB(
        AppSpacing.md,
        AppSpacing.sm,
        AppSpacing.md,
        AppSpacing.xs,
      ),
      child: TextField(
        onChanged: onChanged,
        textInputAction: TextInputAction.search,
        decoration: InputDecoration(
          hintText: hint,
          prefixIcon: const Icon(Icons.search),
          filled: true,
          fillColor: ReadingPalette.of(context).card,
          border: border,
          enabledBorder: border,
        ),
      ),
    );
  }
}

/// The hub's tile for one section.
class SectionTile extends StatelessWidget {
  const SectionTile({
    required this.section,
    required this.index,
    this.subtitle,
    super.key,
  });

  final ConstitutionSection section;
  final int index;
  final String? subtitle;

  @override
  Widget build(BuildContext context) {
    final colors = AppColors.of(context);
    final theme = Theme.of(context).textTheme;
    final (tint, ink) = badgeColors(context, index);
    return Padding(
      padding: const EdgeInsets.symmetric(
        horizontal: AppSpacing.md,
        vertical: AppSpacing.xs,
      ),
      child: Semantics(
        button: true,
        label: '${section.title}, ${subtitle ?? section.subtitle}',
        excludeSemantics: true,
        child: Material(
          color: ReadingPalette.of(context).card,
          shape: RoundedRectangleBorder(
            borderRadius: BorderRadius.circular(20),
            side: BorderSide(color: ReadingPalette.of(context).border),
          ),
          clipBehavior: Clip.antiAlias,
          child: InkWell(
            onTap: () =>
                context.push(AppRoutes.constitutionSection(section.path)),
            child: Padding(
              padding: const EdgeInsets.all(AppSpacing.lg),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Container(
                    width: 56,
                    height: 56,
                    decoration: BoxDecoration(
                      color: tint,
                      borderRadius: BorderRadius.circular(12),
                    ),
                    child: Icon(section.icon, color: ink),
                  ),
                  const SizedBox(height: AppSpacing.md),
                  Text(section.title, style: theme.titleMedium),
                  Text(
                    subtitle ?? section.subtitle,
                    style: theme.bodyMedium?.copyWith(
                      color: colors.onSurfaceVariant,
                    ),
                  ),
                ],
              ),
            ),
          ),
        ),
      ),
    );
  }
}

/// What a section says when nothing in it is served yet.
Widget sectionEmpty(ConstitutionSection section) => switch (section) {
  ConstitutionSection.amendments => const AppEmptyState(
    icon: Icons.edit_note_outlined,
    title: 'Amendment Acts are not in the app yet',
    message:
        'The text of the Constitution (Amendment) Acts has not been added '
        'or reviewed yet. Amendment notes printed with each Article are '
        'shown in its source notes.',
  ),
  _ => AppEmptyState(
    icon: Icons.menu_book_outlined,
    title: 'Nothing here yet',
    message:
        '${section.title} will appear here once their text has been '
        'reviewed and verified against the source.',
  ),
};
