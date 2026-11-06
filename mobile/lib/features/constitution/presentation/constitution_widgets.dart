/// Pieces the Constitution screens share — ADR 0019.
library;

import 'package:flutter/material.dart';
import 'package:go_router/go_router.dart';

import '../../../core/routing/app_router.dart';
import '../../../core/theme/app_colors.dart';
import '../../../core/theme/app_spacing.dart';
import '../data/constitution_repository.dart';
import '../domain/constitution.dart';
import 'reading_chrome.dart';

/// True on the reader above the shell (opened from a citation): its links must stay above the
/// shell, since go_router cannot push a route inside the shell from there.
bool _standalone(BuildContext context) =>
    GoRouterState.of(context).matchedLocation.startsWith('/read/');

/// The reader route for an Article, inside or above the shell as [context] is.
String articleRoute(BuildContext context, String id) => _standalone(context)
    ? AppRoutes.readArticle(id)
    : AppRoutes.constitutionArticle(id);

/// The route for a unit, inside or above the shell as [context] is.
String unitRoute(BuildContext context, String id) => _standalone(context)
    ? AppRoutes.readUnit(id)
    : AppRoutes.constitutionUnit(id);

/// Opens [crumb]: an Article in the reader, a unit on its own screen, or — for
/// a heading the server synthesized without a unit — the outline group (inside
/// the shell; from above it, that switches to the Learn tab).
void openCrumb(BuildContext context, Crumb crumb) {
  final id = crumb.id;
  if (crumb.kind == ItemKind.article && id != null) {
    context.push(articleRoute(context, id));
  } else if (id != null) {
    context.push(unitRoute(context, id));
  } else if (_standalone(context)) {
    context.go(AppRoutes.constitutionGroup(crumb.key));
  } else {
    context.push(AppRoutes.constitutionGroup(crumb.key));
  }
}

/// One row: reference, title and, where the edition omits it, a label saying
/// so. Rows are at least 48 dp tall.
class CrumbTile extends StatelessWidget {
  const CrumbTile({
    required this.crumb,
    this.omitted = false,
    this.depth = 0,
    this.subtitle,
    this.trailing,
    super.key,
  });

  final Crumb crumb;
  final bool omitted;
  final int depth;
  final String? subtitle;
  final Widget? trailing;

  @override
  Widget build(BuildContext context) {
    final colors = AppColors.of(context);
    final theme = Theme.of(context).textTheme;
    final heading = crumb.kind != ItemKind.article;
    final title = crumb.title;
    return Semantics(
      button: true,
      label: [
        crumb.reference,
        ?title,
        if (omitted) 'omitted in this edition',
      ].join(', '),
      excludeSemantics: true,
      child: Padding(
        padding: EdgeInsets.fromLTRB(
          AppSpacing.md + depth * AppSpacing.md,
          AppSpacing.xxs,
          AppSpacing.md,
          AppSpacing.xxs,
        ),
        child: ReadingCard(
          onTap: () => openCrumb(context, crumb),
          padding: const EdgeInsets.symmetric(
            horizontal: AppSpacing.md,
            vertical: AppSpacing.sm,
          ),
          child: ConstrainedBox(
            constraints: const BoxConstraints(minHeight: 40),
            child: Row(
              children: [
                Expanded(
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Text(
                        crumb.reference,
                        style: (heading ? theme.titleSmall : theme.labelLarge)
                            ?.copyWith(color: colors.primary),
                      ),
                      if (title != null && title.isNotEmpty)
                        Text(
                          title,
                          style: theme.bodyMedium?.copyWith(
                            color: omitted ? colors.onSurfaceVariant : null,
                          ),
                        ),
                      if (subtitle != null)
                        Text(
                          subtitle!,
                          style: theme.bodySmall?.copyWith(
                            color: colors.onSurfaceVariant,
                          ),
                        ),
                    ],
                  ),
                ),
                if (omitted) const OmittedChip(),
                ?trailing,
                Icon(Icons.chevron_right, color: colors.onSurfaceVariant),
              ],
            ),
          ),
        ),
      ),
    );
  }
}

class OmittedChip extends StatelessWidget {
  const OmittedChip({super.key});

  @override
  Widget build(BuildContext context) {
    final colors = AppColors.of(context);
    return Container(
      margin: const EdgeInsets.symmetric(horizontal: AppSpacing.xs),
      padding: const EdgeInsets.symmetric(
        horizontal: AppSpacing.xs,
        vertical: 2,
      ),
      decoration: BoxDecoration(
        color: colors.surfaceVariant,
        borderRadius: BorderRadius.circular(999),
      ),
      child: Text(
        'Omitted',
        style: Theme.of(
          context,
        ).textTheme.labelSmall?.copyWith(color: colors.onSurfaceVariant),
      ),
    );
  }
}

/// Says which edition is on screen, and when it is the device's saved copy.
class EditionBanner extends StatelessWidget {
  const EditionBanner({required this.loaded, this.edition, super.key});

  final Loaded<Object?> loaded;
  final Edition? edition;

  @override
  Widget build(BuildContext context) {
    final colors = AppColors.of(context);
    final theme = Theme.of(context).textTheme;
    final saved = loaded.savedAt;
    final label = edition?.label;
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        if (label != null)
          Padding(
            padding: const EdgeInsets.only(bottom: AppSpacing.xs),
            child: Text(
              label,
              style: theme.labelMedium?.copyWith(
                color: colors.onSurfaceVariant,
              ),
            ),
          ),
        if (loaded.fromDevice)
          Container(
            padding: const EdgeInsets.all(AppSpacing.sm),
            margin: const EdgeInsets.only(bottom: AppSpacing.sm),
            decoration: BoxDecoration(
              color: colors.surfaceVariant,
              borderRadius: BorderRadius.circular(12),
            ),
            child: Row(
              children: [
                Icon(Icons.cloud_off_outlined, color: colors.onSurfaceVariant),
                const SizedBox(width: AppSpacing.xs),
                Expanded(
                  child: Text(
                    'You are offline. Showing the copy saved on this device'
                    '${saved == null ? '' : ' on ${_date(saved)}'}'
                    '${loaded.edition == null ? '' : ' (edition ${loaded.edition})'}.',
                    style: theme.bodySmall,
                  ),
                ),
              ],
            ),
          ),
      ],
    );
  }

  static String _date(DateTime at) =>
      '${at.day.toString().padLeft(2, '0')}-${at.month.toString().padLeft(2, '0')}-${at.year}';
}

/// "Previous" and "Next" in printed order.
class NeighbourBar extends StatelessWidget {
  const NeighbourBar({required this.previous, required this.next, super.key});

  final Crumb? previous;
  final Crumb? next;

  @override
  Widget build(BuildContext context) {
    return Row(
      children: [
        Expanded(
          child: previous == null
              ? const SizedBox.shrink()
              : OutlinedButton.icon(
                  onPressed: () => openCrumb(context, previous!),
                  icon: const Icon(Icons.arrow_back),
                  label: Text(
                    previous!.reference,
                    overflow: TextOverflow.ellipsis,
                  ),
                ),
        ),
        const SizedBox(width: AppSpacing.sm),
        Expanded(
          child: next == null
              ? const SizedBox.shrink()
              : OutlinedButton.icon(
                  onPressed: () => openCrumb(context, next!),
                  iconAlignment: IconAlignment.end,
                  icon: const Icon(Icons.arrow_forward),
                  label: Text(next!.reference, overflow: TextOverflow.ellipsis),
                ),
        ),
      ],
    );
  }
}

/// The path to an item: "Part V › Chapter I › The President …".
class LocationTrail extends StatelessWidget {
  const LocationTrail({required this.location, super.key});

  final List<Crumb> location;

  @override
  Widget build(BuildContext context) {
    if (location.isEmpty) return const SizedBox.shrink();
    final colors = AppColors.of(context);
    return Wrap(
      crossAxisAlignment: WrapCrossAlignment.center,
      children: [
        for (final (index, crumb) in location.indexed) ...[
          if (index > 0)
            Icon(Icons.chevron_right, size: 16, color: colors.onSurfaceVariant),
          TextButton(
            onPressed: () => openCrumb(context, crumb),
            child: Text(
              crumb.kind == ItemKind.subheading
                  ? (crumb.title ?? '')
                  : crumb.ident,
            ),
          ),
        ],
      ],
    );
  }
}
