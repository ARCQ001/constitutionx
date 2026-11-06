/// Search and facet filtering for a long content library (Scenarios, Role Play).
///
/// A search field over each item's text and one row of facet chips (a role or a topic).
/// Filtering is local: the server still decides what is served.
library;

import 'package:flutter/material.dart';

import '../../core/theme/app_colors.dart';
import '../../core/theme/app_motion.dart';
import '../../core/theme/app_spacing.dart';

/// A restrained pastel tint for a facet (a role or a topic), stable for its name and
/// readable in light and dark themes.
Color facetTint(BuildContext context, String name) {
  const hues = [205.0, 150.0, 30.0, 270.0, 340.0, 95.0, 180.0, 55.0];
  final hue =
      hues[name.codeUnits.fold<int>(0, (a, b) => (a * 31 + b) & 0xFFFF) %
          hues.length];
  final dark = Theme.of(context).brightness == Brightness.dark;
  return HSLColor.fromAHSL(
    1,
    hue,
    dark ? 0.30 : 0.55,
    dark ? 0.24 : 0.90,
  ).toColor();
}

class AppLibraryFilter extends StatefulWidget {
  const AppLibraryFilter({
    required this.facets,
    required this.selected,
    required this.onFacet,
    required this.onQuery,
    required this.hint,
    required this.shown,
    required this.total,
    super.key,
  });

  /// Facet labels in display order.
  final List<String> facets;

  /// The selected facet, or null for all.
  final String? selected;
  final ValueChanged<String?> onFacet;
  final ValueChanged<String> onQuery;
  final String hint;
  final int shown;
  final int total;

  @override
  State<AppLibraryFilter> createState() => _AppLibraryFilterState();
}

class _AppLibraryFilterState extends State<AppLibraryFilter> {
  final _query = TextEditingController();

  @override
  void dispose() {
    _query.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final facets = widget.facets;
    final selected = widget.selected;
    final onFacet = widget.onFacet;
    final shown = widget.shown;
    final total = widget.total;
    final colors = AppColors.of(context);
    final text = Theme.of(context).textTheme;
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        Padding(
          padding: const EdgeInsets.fromLTRB(
            AppSpacing.md,
            AppSpacing.sm,
            AppSpacing.md,
            AppSpacing.xs,
          ),
          child: TextField(
            controller: _query,
            onChanged: widget.onQuery,
            textInputAction: TextInputAction.search,
            decoration: InputDecoration(
              hintText: widget.hint,
              prefixIcon: const Icon(Icons.search),
              isDense: true,
              filled: true,
              fillColor: colors.surface,
              border: OutlineInputBorder(
                borderRadius: BorderRadius.circular(AppRadius.pill),
                borderSide: BorderSide(
                  color: colors.outline.withValues(alpha: AppOpacity.border),
                ),
              ),
              enabledBorder: OutlineInputBorder(
                borderRadius: BorderRadius.circular(AppRadius.pill),
                borderSide: BorderSide(
                  color: colors.outline.withValues(alpha: AppOpacity.border),
                ),
              ),
              focusedBorder: OutlineInputBorder(
                borderRadius: BorderRadius.circular(AppRadius.pill),
                borderSide: BorderSide(color: colors.primary, width: 2),
              ),
            ),
          ),
        ),
        // Sized by its chips, not a fixed height, so the row grows with the
        // text scale instead of clipping (REQ-A11Y-005).
        SingleChildScrollView(
          scrollDirection: Axis.horizontal,
          padding: const EdgeInsets.symmetric(horizontal: AppSpacing.md),
          child: Row(
            children: [
              for (final facet in [null, ...facets])
                Padding(
                  padding: const EdgeInsets.only(right: AppSpacing.xs),
                  child: ChoiceChip(
                    label: Text(facet ?? 'All'),
                    selected: selected == facet,
                    onSelected: (_) => onFacet(facet),
                  ),
                ),
            ],
          ),
        ),
        Padding(
          padding: const EdgeInsets.fromLTRB(
            AppSpacing.md,
            AppSpacing.xxs,
            AppSpacing.md,
            AppSpacing.xs,
          ),
          child: Semantics(
            liveRegion: true,
            child: Text(
              shown == total ? '$total available' : '$shown of $total shown',
              style: text.labelMedium?.copyWith(color: colors.onSurfaceVariant),
            ),
          ),
        ),
      ],
    );
  }
}

/// True when every word of [query] occurs in one of [fields] (case-insensitive).
bool matchesQuery(String query, Iterable<String?> fields) {
  final words = query
      .toLowerCase()
      .split(RegExp(r'\s+'))
      .where((w) => w.isNotEmpty);
  if (words.isEmpty) return true;
  final haystack = fields.whereType<String>().join(' ').toLowerCase();
  return words.every(haystack.contains);
}
