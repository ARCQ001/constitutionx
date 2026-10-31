/// The Constitution, in its official structure — Learn, ADR 0019.
///
/// The entry to complete source coverage: "Continue reading" (the user's last
/// place), the device copy for offline reading, then the Preamble, every Part,
/// the Schedules and the Appendices in printed order, with search and
/// bookmarks a tap away. Every Article is reachable from a Part (and its
/// Chapters and sub-headings). Guided lessons are a separate section of Learn,
/// labelled as grouped for learning: this screen is the official structure.
library;

import '../../amendments/presentation/amendment_screens.dart';
import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';

import '../../../core/routing/app_router.dart';
import '../../../core/theme/app_colors.dart';
import '../../../core/theme/app_spacing.dart';
import '../../../shared/components/app_card.dart';
import '../../../shared/components/app_empty_state.dart';
import '../../../shared/components/app_error_state.dart';
import '../../../shared/components/app_section_header.dart';
import '../../../shared/components/app_skeleton.dart';
import '../../../shared/models/view_state.dart';
import '../application/constitution_controllers.dart';
import '../data/constitution_repository.dart';
import '../domain/constitution.dart';
import 'constitution_sections.dart';
import 'constitution_widgets.dart';
import 'reading_chrome.dart';

class ConstitutionScreen extends ConsumerStatefulWidget {
  const ConstitutionScreen({super.key});

  @override
  ConsumerState<ConstitutionScreen> createState() => _ConstitutionScreenState();
}

class _ConstitutionScreenState extends ConsumerState<ConstitutionScreen> {
  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (!mounted) return;
      if (ref.read(outlineControllerProvider) is ViewInitial) {
        unawaited(ref.read(outlineControllerProvider.notifier).load());
      }
    });
  }

  void _load() =>
      unawaited(ref.read(outlineControllerProvider.notifier).load());

  @override
  Widget build(BuildContext context) {
    final state = ref.watch(outlineControllerProvider);
    return Scaffold(
      appBar: AppBar(
        leading: const ReadingBackButton(),
        title: const Text('English'),
        actions: [
          IconButton(
            tooltip: 'Search',
            icon: const Icon(Icons.search),
            onPressed: () => context.push(AppRoutes.constitutionSearch),
          ),
          IconButton(
            tooltip: 'Bookmarks',
            icon: const Icon(Icons.bookmarks_outlined),
            onPressed: () => context.push(AppRoutes.constitutionBookmarks),
          ),
        ],
      ),
      body: SafeArea(
        child: switch (state) {
          ViewInitial() => const SizedBox.shrink(),
          ViewLoading() => const _OutlineSkeleton(),
          ViewSuccess(:final data) => RefreshIndicator(
            onRefresh: () =>
                ref.read(outlineControllerProvider.notifier).load(),
            child: _OutlineBody(loaded: data),
          ),
          ViewEmpty() => AppEmptyState(
            icon: Icons.menu_book_outlined,
            title: 'Nothing to read yet',
            message:
                'The Constitution will appear here once its text has been '
                'reviewed and verified against the source.',
            actionLabel: 'Check again',
            onAction: _load,
          ),
          ViewError(:final message, :final retryable) => AppErrorState(
            message: message,
            onRetry: retryable ? _load : null,
          ),
        },
      ),
    );
  }
}

class _OutlineBody extends ConsumerWidget {
  const _OutlineBody({required this.loaded});

  final Loaded<Outline> loaded;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final outline = loaded.value;
    final preamble = outline.items
        .where((i) => i.depth == 0 && i.crumb.kind == ItemKind.preamble)
        .firstOrNull;
    final schedules = sectionEntries(
      outline,
      ConstitutionSection.schedules,
    ).length;
    final rows = <Widget>[
      Padding(
        padding: const EdgeInsets.fromLTRB(
          AppSpacing.md,
          AppSpacing.sm,
          AppSpacing.md,
          0,
        ),
        child: EditionBanner(loaded: loaded, edition: outline.edition),
      ),
      if (preamble != null) _PreambleHero(crumb: preamble.crumb),
      for (final (index, section) in ConstitutionSection.values.indexed)
        SectionTile(
          section: section,
          index: index + 5,
          subtitle: switch (section) {
            ConstitutionSection.parts =>
              '${outline.articleCount} Article entries · Preamble, Parts and Articles',
            ConstitutionSection.schedules =>
              schedules == 1 ? '1 Schedule' : '$schedules Schedules',
            _ => null,
          },
        ),
      const _Header('On this device'),
      const _ContinueReading(),
      const _OfflineCopyCard(),
      const SizedBox(height: AppSpacing.xl),
    ];
    return ListView.builder(
      itemCount: rows.length,
      itemBuilder: (context, i) => rows[i],
    );
  }
}

class _Header extends StatelessWidget {
  const _Header(this.title);

  final String title;

  @override
  Widget build(BuildContext context) => Padding(
    padding: const EdgeInsets.fromLTRB(
      AppSpacing.md,
      AppSpacing.lg,
      AppSpacing.md,
      AppSpacing.xs,
    ),
    child: AppSectionHeader(title: title),
  );
}

/// "Introduction — The Preamble" with the opening of its text; opens it.
class _PreambleHero extends ConsumerStatefulWidget {
  const _PreambleHero({required this.crumb});

  final Crumb crumb;

  @override
  ConsumerState<_PreambleHero> createState() => _PreambleHeroState();
}

class _PreambleHeroState extends ConsumerState<_PreambleHero> {
  @override
  void initState() {
    super.initState();
    final id = widget.crumb.id;
    if (id == null) return;
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (!mounted) return;
      if (ref.read(unitControllerProvider(id)) is ViewInitial) {
        unawaited(ref.read(unitControllerProvider(id).notifier).load());
      }
    });
  }

  @override
  Widget build(BuildContext context) {
    final id = widget.crumb.id;
    final colors = AppColors.of(context);
    final theme = Theme.of(context).textTheme;
    final unit = id == null ? null : ref.watch(unitControllerProvider(id));
    final text = switch (unit) {
      ViewSuccess(:final data) => _opening(data.value.officialText),
      _ => null,
    };
    return Padding(
      padding: const EdgeInsets.fromLTRB(
        AppSpacing.md,
        AppSpacing.sm,
        AppSpacing.md,
        AppSpacing.md,
      ),
      child: Semantics(
        button: true,
        label: 'Introduction, The Preamble',
        child: Material(
          color: colors.primary,
          borderRadius: BorderRadius.circular(20),
          clipBehavior: Clip.antiAlias,
          child: InkWell(
            onTap: () => openCrumb(context, widget.crumb),
            child: Padding(
              padding: const EdgeInsets.all(AppSpacing.lg),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Container(
                    padding: const EdgeInsets.symmetric(
                      horizontal: AppSpacing.sm,
                      vertical: AppSpacing.xxs,
                    ),
                    decoration: BoxDecoration(
                      color: colors.onPrimary.withValues(alpha: 0.16),
                      borderRadius: BorderRadius.circular(999),
                    ),
                    child: Text(
                      'INTRODUCTION',
                      style: theme.labelMedium?.copyWith(
                        color: colors.onPrimary,
                        letterSpacing: 1.2,
                      ),
                    ),
                  ),
                  const SizedBox(height: AppSpacing.sm),
                  Text(
                    'The Preamble',
                    style: theme.headlineSmall?.copyWith(
                      color: colors.onPrimary,
                    ),
                  ),
                  if (text != null) ...[
                    const SizedBox(height: AppSpacing.xs),
                    Text(
                      text,
                      maxLines: 3,
                      overflow: TextOverflow.ellipsis,
                      style: theme.bodyMedium?.copyWith(
                        color: colors.onPrimary.withValues(alpha: 0.8),
                        letterSpacing: 0.4,
                      ),
                    ),
                  ],
                ],
              ),
            ),
          ),
        ),
      ),
    );
  }

  /// The words after the "PREAMBLE" heading, without note markers.
  static String? _opening(String? text) {
    if (text == null) return null;
    final body = text.split('\n---\n').first.split('\n');
    final lines = body.first.trim().toUpperCase() == 'PREAMBLE'
        ? body.skip(1)
        : body;
    return lines
        .join(' ')
        .replaceAll(RegExp(r'\[\^\d+\]'), '')
        .replaceAll(RegExp(r'[\[\]_]'), '')
        .replaceAll(RegExp(r'\s+'), ' ')
        .trim();
  }
}

/// One section of the hub: its cards, searchable, in printed order.
class ConstitutionSectionScreen extends ConsumerStatefulWidget {
  const ConstitutionSectionScreen({required this.section, super.key});

  final ConstitutionSection section;

  @override
  ConsumerState<ConstitutionSectionScreen> createState() =>
      _ConstitutionSectionScreenState();
}

class _ConstitutionSectionScreenState
    extends ConsumerState<ConstitutionSectionScreen> {
  var _query = '';

  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (!mounted) return;
      if (ref.read(outlineControllerProvider) is ViewInitial) {
        unawaited(ref.read(outlineControllerProvider.notifier).load());
      }
    });
  }

  @override
  Widget build(BuildContext context) {
    final section = widget.section;
    if (section == ConstitutionSection.amendments) {
      return Scaffold(
        appBar: AppBar(
          leading: const ReadingBackButton(),
          title: Text(section.title),
        ),
        body: const SafeArea(child: AmendmentListBody()),
      );
    }
    final state = ref.watch(outlineControllerProvider);
    return Scaffold(
      appBar: AppBar(
        leading: const ReadingBackButton(),
        title: Text(section.title),
      ),
      body: SafeArea(
        child: switch (state) {
          ViewInitial() => const SizedBox.shrink(),
          ViewLoading() => const _OutlineSkeleton(),
          ViewEmpty() => sectionEmpty(section),
          ViewError(:final message, :final retryable) => AppErrorState(
            message: message,
            onRetry: retryable
                ? () => unawaited(
                    ref.read(outlineControllerProvider.notifier).load(),
                  )
                : null,
          ),
          ViewSuccess(:final data) => _sectionBody(data),
        },
      ),
    );
  }

  Widget _sectionBody(Loaded<Outline> loaded) {
    final section = widget.section;
    final entries = sectionEntries(loaded.value, section);
    if (entries.isEmpty) return sectionEmpty(section);
    final shown = [
      for (final (index, entry) in entries.indexed)
        if (entry.matches(_query)) (index, entry),
    ];
    return ListView.builder(
      itemCount: shown.length + 2,
      itemBuilder: (context, i) {
        if (i == 0) {
          return SectionSearchField(
            hint: 'Search in ${section.title}…',
            onChanged: (value) => setState(() => _query = value),
          );
        }
        if (i == shown.length + 1) {
          return shown.isEmpty
              ? const Padding(
                  padding: EdgeInsets.all(AppSpacing.lg),
                  child: Text('Nothing here matches that.'),
                )
              : const SizedBox(height: AppSpacing.xl);
        }
        final (index, entry) = shown[i - 1];
        return SectionCard(entry: entry, index: index);
      },
    );
  }
}

class _ContinueReading extends ConsumerWidget {
  const _ContinueReading();

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final latest = ref.watch(continueReadingProvider).value;
    if (latest == null) return const SizedBox.shrink();
    final [kind, id] = latest.itemKey.split(':');
    return Padding(
      padding: const EdgeInsets.symmetric(
        horizontal: AppSpacing.md,
        vertical: AppSpacing.xs,
      ),
      child: AppCard(
        semanticLabel: 'Continue reading ${latest.label}',
        onTap: () => context.push(
          kind == 'article'
              ? AppRoutes.constitutionArticle(id)
              : AppRoutes.constitutionUnit(id),
        ),
        child: Row(
          children: [
            const Icon(Icons.bookmark_added_outlined),
            const SizedBox(width: AppSpacing.sm),
            Expanded(
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Text(
                    'Continue reading',
                    style: Theme.of(context).textTheme.labelMedium,
                  ),
                  Text(
                    latest.label,
                    style: Theme.of(context).textTheme.titleSmall,
                  ),
                ],
              ),
            ),
            const Icon(Icons.chevron_right),
          ],
        ),
      ),
    );
  }
}

class _OfflineCopyCard extends ConsumerWidget {
  const _OfflineCopyCard();

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final state = ref.watch(offlineCopyProvider);
    final colors = AppColors.of(context);
    final theme = Theme.of(context).textTheme;
    final (String text, bool busy) = switch (state) {
      ViewInitial() => ('Checking the copy on this device…', true),
      ViewLoading() => ('Saving the Constitution on this device…', true),
      ViewSuccess(:final data) => (
        '$data Articles saved on this device for offline reading.',
        false,
      ),
      ViewEmpty() => (
        'Save the whole Constitution on this device to read it offline.',
        false,
      ),
      ViewError(:final message) => (message, false),
    };
    return Padding(
      padding: const EdgeInsets.symmetric(
        horizontal: AppSpacing.md,
        vertical: AppSpacing.xs,
      ),
      child: AppCard(
        child: Row(
          children: [
            Icon(Icons.download_for_offline_outlined, color: colors.primary),
            const SizedBox(width: AppSpacing.sm),
            Expanded(child: Text(text, style: theme.bodyMedium)),
            if (busy)
              const SizedBox.square(
                dimension: 24,
                child: CircularProgressIndicator(strokeWidth: 2),
              )
            else
              TextButton(
                onPressed: () => unawaited(
                  ref.read(offlineCopyProvider.notifier).download(),
                ),
                child: Text(state is ViewSuccess ? 'Update' : 'Save'),
              ),
          ],
        ),
      ),
    );
  }
}

class _OutlineSkeleton extends StatelessWidget {
  const _OutlineSkeleton();

  @override
  Widget build(BuildContext context) => Semantics(
    label: 'Loading the Constitution',
    child: ExcludeSemantics(
      child: ListView.builder(
        itemCount: 8,
        itemBuilder: (context, index) => const Padding(
          padding: EdgeInsets.only(bottom: AppSpacing.xs),
          child: AppListItemSkeleton(),
        ),
      ),
    ),
  );
}

/// The outline below one heading that has no unit of its own on the server (a
/// Part known only from its Articles): its items, indented by depth.
class ConstitutionGroupScreen extends ConsumerWidget {
  const ConstitutionGroupScreen({required this.groupKey, super.key});

  final String groupKey;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final state = ref.watch(outlineControllerProvider);
    final items = switch (state) {
      ViewSuccess(:final data) => data.value.items,
      _ => const <OutlineItem>[],
    };
    final start = items.indexWhere((i) => i.crumb.key == groupKey);
    final children = <OutlineItem>[];
    if (start >= 0) {
      for (final item in items.skip(start + 1)) {
        if (item.depth <= items[start].depth) break;
        children.add(item);
      }
    }
    return Scaffold(
      appBar: AppBar(
        leading: const ReadingBackButton(),
        title: Text(start >= 0 ? items[start].crumb.reference : 'Contents'),
      ),
      body: children.isEmpty
          ? const AppEmptyState(
              title: 'Nothing here yet',
              message: 'Nothing under this heading has been verified yet.',
            )
          : ListView.builder(
              itemCount: children.length,
              itemBuilder: (context, i) => CrumbTile(
                crumb: children[i].crumb,
                omitted: children[i].omitted,
                depth: (children[i].depth - items[start].depth - 1).clamp(0, 4),
              ),
            ),
    );
  }
}
