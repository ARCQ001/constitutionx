/// Home — section 4 (module 2), section 24; REQ-FE-003, REQ-UIX-008,
/// REQ-UIX-012.
///
/// Built only from what the APIs really provide: the server's XP total and
/// streak, the queue's state, what the user left in progress, and the way to
/// each working module. No level, recommendation, achievement or analytic is
/// shown, because none exists yet. Each section has its own loading, error
/// and empty states.
library;

import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';

import '../../../core/routing/app_router.dart';
import '../../../core/theme/app_colors.dart';
import '../../../core/theme/app_motion.dart';
import '../../../core/theme/app_spacing.dart';
import '../../../core/theme/app_typography.dart';
import '../../../shared/components/app_card.dart';
import '../../../shared/components/app_error_state.dart';
import '../../../shared/components/app_list_tile.dart';
import '../../../shared/components/app_section_header.dart';
import '../../../shared/components/app_skeleton.dart';
import '../../../shared/models/view_state.dart';
import '../../progress/application/progress_controller.dart';
import '../../progress/domain/progress.dart';
import '../../progress/presentation/sync_status_card.dart';
import '../application/home_controller.dart';

class HomeScreen extends ConsumerStatefulWidget {
  const HomeScreen({super.key});

  @override
  ConsumerState<HomeScreen> createState() => _HomeScreenState();
}

class _HomeScreenState extends ConsumerState<HomeScreen> {
  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (!mounted) return;
      if (ref.read(progressControllerProvider).items is ViewInitial<int>) {
        ref.read(progressControllerProvider.notifier).load();
      } else {
        ref.read(progressControllerProvider.notifier).refreshSummary();
      }
    });
  }

  @override
  Widget build(BuildContext context) {
    ref.listen(progressControllerProvider, (_, next) {
      if (next.items is ViewSuccess<int>) {
        ref.read(homeControllerProvider.notifier).show(next.inProgress);
      }
    });
    final summary = ref.watch(
      progressControllerProvider.select((s) => s.summary),
    );
    return Scaffold(
      appBar: AppBar(title: const Text('Home')),
      body: SafeArea(
        child: RefreshIndicator(
          onRefresh: () => ref.read(progressControllerProvider.notifier).load(),
          child: ListView(
            padding: const EdgeInsets.all(AppSpacing.md),
            children: [
              _SummarySection(
                summary: summary,
                onRetry: () => ref
                    .read(progressControllerProvider.notifier)
                    .refreshSummary(),
              ),
              const SizedBox(height: AppSpacing.md),
              const SyncStatusCard(),
              const _ContinueSection(),
              const SizedBox(height: AppSpacing.md),
              const AppSectionHeader(title: 'Explore'),
              const _Destinations(),
            ],
          ),
        ),
      ),
    );
  }
}

class _SummarySection extends StatelessWidget {
  const _SummarySection({required this.summary, required this.onRetry});

  final ViewState<GamificationSummary> summary;
  final VoidCallback onRetry;

  @override
  Widget build(BuildContext context) => switch (summary) {
    ViewInitial() || ViewEmpty() => const SizedBox.shrink(),
    ViewLoading() => Semantics(
      label: 'Loading your progress',
      child: const ExcludeSemantics(child: AppSkeleton(height: 96)),
    ),
    ViewSuccess(:final data) => _SummaryTiles(summary: data),
    ViewError(:final message, :final retryable) => AppCard(
      child: AppErrorState(
        title: "Your progress didn't load",
        message: message,
        onRetry: retryable ? onRetry : null,
      ),
    ),
  };
}

class _SummaryTiles extends StatelessWidget {
  const _SummaryTiles({required this.summary});

  final GamificationSummary summary;

  @override
  Widget build(BuildContext context) {
    final xp = summary.xpTotal;
    final days = summary.streakDays;
    return Row(
      children: [
        Expanded(
          child: _Stat(value: '$xp', label: 'XP', semantics: '$xp XP earned'),
        ),
        const SizedBox(width: AppSpacing.sm),
        Expanded(
          child: _Stat(
            value: '$days',
            label: days == 1 ? 'day streak' : 'days streak',
            semantics: days == 1 ? '1 day streak' : '$days days streak',
          ),
        ),
      ],
    );
  }
}

class _Stat extends StatelessWidget {
  const _Stat({
    required this.value,
    required this.label,
    required this.semantics,
  });

  final String value;
  final String label;
  final String semantics;

  @override
  Widget build(BuildContext context) {
    final textTheme = Theme.of(context).textTheme;
    final colors = AppColors.of(context);
    return AppCard(
      semanticLabel: semantics,
      child: ExcludeSemantics(
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Text(value, style: textTheme.headlineMedium),
            Text(
              label,
              style: textTheme.bodyMedium?.copyWith(
                color: colors.onSurfaceVariant,
              ),
            ),
          ],
        ),
      ),
    );
  }
}

class _ContinueSection extends ConsumerWidget {
  const _ContinueSection();

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final state = ref.watch(homeControllerProvider);
    final items = switch (state) {
      ViewSuccess(:final data) => data,
      _ => null,
    };
    if (state is ViewLoading) {
      return const Padding(
        padding: EdgeInsets.only(top: AppSpacing.md),
        child: AppListItemSkeleton(),
      );
    }
    if (items == null) return const SizedBox.shrink();
    return Padding(
      padding: const EdgeInsets.only(top: AppSpacing.md),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          const AppSectionHeader(title: 'Continue learning'),
          for (final (index, item) in items.indexed)
            Padding(
              padding: const EdgeInsets.only(bottom: AppSpacing.xs),
              // The most recent item leads as the navy hero card with its
              // gold "Continue" pill; the rest follow as quiet rows.
              child: index == 0
                  ? _ContinueHero(
                      eyebrow: item.eyebrow,
                      title: item.title,
                      semanticLabel:
                          '${item.eyebrow ?? ''}, ${item.title}, in progress',
                      onTap: () => _open(context, item.key),
                    )
                  : AppCard(
                      padding: EdgeInsets.zero,
                      child: AppListTile(
                        title: item.title,
                        subtitle: item.eyebrow,
                        semanticLabel:
                            '${item.eyebrow ?? ''}, ${item.title}, in progress',
                        onTap: () => _open(context, item.key),
                      ),
                    ),
            ),
        ],
      ),
    );
  }

  static void _open(BuildContext context, ContentKey key) =>
      switch (key.content) {
        ProgressContent.article => context.push(AppRoutes.article(key.id)),
        ProgressContent.learnModule => context.go(
          AppRoutes.learnModule(key.id),
        ),
        ProgressContent.quiz => context.go(AppRoutes.quiz(key.id)),
      };
}

/// The main continue action: a navy card with a serif title and a gold pill.
///
/// The whole card is the touch target (well over 48 dp) and one semantic
/// button; the pill is its visible call to action.
class _ContinueHero extends StatelessWidget {
  const _ContinueHero({
    required this.eyebrow,
    required this.title,
    required this.semanticLabel,
    required this.onTap,
  });

  final String? eyebrow;
  final String title;
  final String semanticLabel;
  final VoidCallback onTap;

  @override
  Widget build(BuildContext context) {
    final colors = AppColors.of(context);
    return Semantics(
      button: true,
      label: semanticLabel,
      excludeSemantics: true,
      onTap: onTap,
      child: Material(
        color: colors.hero,
        borderRadius: BorderRadius.circular(AppRadius.xl),
        clipBehavior: Clip.antiAlias,
        child: InkWell(
          onTap: onTap,
          splashColor: colors.onHero.withValues(alpha: AppOpacity.pressed),
          highlightColor: colors.onHero.withValues(alpha: AppOpacity.hover),
          child: Padding(
            padding: const EdgeInsets.all(AppSpacing.lg),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                if (eyebrow case final eyebrow?) ...[
                  Text(
                    eyebrow.toUpperCase(),
                    style: AppTypography.overline.copyWith(
                      color: colors.secondary,
                    ),
                  ),
                  const SizedBox(height: AppSpacing.xs),
                ],
                Text(
                  title,
                  style: AppTypography.headlineMedium.copyWith(
                    color: colors.onHero,
                  ),
                ),
                const SizedBox(height: AppSpacing.md),
                Container(
                  constraints: const BoxConstraints(
                    minHeight: AppTouchTarget.minimum,
                  ),
                  padding: const EdgeInsets.symmetric(
                    horizontal: AppSpacing.lg,
                    vertical: AppSpacing.sm,
                  ),
                  decoration: BoxDecoration(
                    color: colors.secondary,
                    borderRadius: BorderRadius.circular(AppRadius.pill),
                  ),
                  child: Row(
                    mainAxisSize: MainAxisSize.min,
                    children: [
                      Flexible(
                        child: Text(
                          'Continue',
                          style: AppTypography.labelLarge.copyWith(
                            color: colors.onSecondary,
                          ),
                        ),
                      ),
                      const SizedBox(width: AppSpacing.xs),
                      Icon(
                        Icons.arrow_forward,
                        size: AppIconSize.sm,
                        color: colors.onSecondary,
                      ),
                    ],
                  ),
                ),
              ],
            ),
          ),
        ),
      ),
    );
  }
}

class _Destinations extends StatelessWidget {
  const _Destinations();

  @override
  Widget build(BuildContext context) {
    const destinations = [
      (
        Icons.menu_book_outlined,
        'Articles',
        'Read the Constitution',
        AppRoutes.articles,
      ),
      (Icons.school_outlined, 'Learn', 'Modules in order', AppRoutes.learn),
      (
        Icons.quiz_outlined,
        'Quizzes',
        'Check what you know',
        AppRoutes.quizzes,
      ),
      (
        Icons.ondemand_video_outlined,
        'Videos',
        'Watch, pause and pick up where you left off',
        AppRoutes.videos,
      ),
      (
        Icons.auto_awesome_outlined,
        'AI Teacher',
        'Ask with sources, in English or Hindi',
        AppRoutes.aiTeacher,
      ),
      (
        Icons.gavel_outlined,
        'Real-life scenarios',
        'How the Constitution applies to a situation',
        AppRoutes.scenarios,
      ),
      (
        Icons.theater_comedy_outlined,
        'Role Play',
        'Act as a constitutional office',
        AppRoutes.rolePlayList,
      ),
      (Icons.person_outline, 'Profile', 'Your account', AppRoutes.profile),
    ];
    return Column(
      children: [
        for (final (icon, title, subtitle, route) in destinations)
          Padding(
            padding: const EdgeInsets.only(bottom: AppSpacing.xs),
            child: AppCard(
              padding: EdgeInsets.zero,
              child: AppListTile(
                leading: _DestinationIcon(icon: icon),
                title: title,
                subtitle: subtitle,
                semanticLabel: '$title, $subtitle',
                onTap: () =>
                    route == AppRoutes.rolePlayList ||
                        route == AppRoutes.scenarios ||
                        route == AppRoutes.aiTeacher ||
                        route == AppRoutes.videos
                    ? context.push(route)
                    : context.go(route),
              ),
            ),
          ),
      ],
    );
  }
}

/// A destination glyph on a soft rounded tile, in the accent colour.
class _DestinationIcon extends StatelessWidget {
  const _DestinationIcon({required this.icon});

  final IconData icon;

  @override
  Widget build(BuildContext context) {
    final colors = AppColors.of(context);
    return Container(
      padding: const EdgeInsets.all(AppSpacing.xs),
      decoration: BoxDecoration(
        color: colors.surfaceVariant,
        borderRadius: BorderRadius.circular(AppRadius.md),
      ),
      child: Icon(icon, color: colors.primary),
    );
  }
}
