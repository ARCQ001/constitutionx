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
      appBar: AppBar(
        toolbarHeight: 64,
        titleSpacing: AppSpacing.md,
        title: const _BrandTitle(),
        actions: [
          IconButton(
            tooltip: 'Profile',
            icon: const Icon(Icons.account_circle_outlined),
            onPressed: () => context.go(AppRoutes.profile),
          ),
        ],
      ),
      body: SafeArea(
        child: RefreshIndicator(
          onRefresh: () => ref.read(progressControllerProvider.notifier).load(),
          child: ListView(
            padding: const EdgeInsets.all(AppSpacing.md),
            children: [
              const _SearchEntry(),
              const SizedBox(height: AppSpacing.sm),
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
              const _PreambleCard(),
              const SizedBox(height: AppSpacing.lg),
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
    final colors = AppColors.of(context);
    final xp = summary.xpTotal;
    final days = summary.streakDays;
    final streak = days == 1 ? '1 day streak' : '$days days streak';
    return AppCard(
      child: Row(
        children: [
          Container(
            width: 44,
            height: 44,
            decoration: BoxDecoration(
              color: colors.secondary.withValues(alpha: 0.12),
              shape: BoxShape.circle,
            ),
            child: Icon(Icons.local_fire_department, color: colors.secondary),
          ),
          const SizedBox(width: AppSpacing.sm),
          Expanded(
            child: Semantics(
              container: true,
              label: streak,
              excludeSemantics: true,
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Text(
                    days == 1 ? '1-day civic streak' : '$days-day civic streak',
                    style: AppTypography.titleMedium.copyWith(
                      color: colors.onSurface,
                    ),
                  ),
                  Text(
                    days > 0
                        ? 'Keep learning today to keep it going'
                        : 'Complete something today to start one',
                    style: AppTypography.bodySmall.copyWith(
                      color: colors.onSurfaceVariant,
                    ),
                  ),
                ],
              ),
            ),
          ),
          const SizedBox(width: AppSpacing.sm),
          Semantics(
            container: true,
            label: '$xp XP earned',
            excludeSemantics: true,
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.end,
              children: [
                Text(
                  '$xp',
                  style: AppTypography.headlineMedium.copyWith(
                    color: colors.secondary,
                  ),
                ),
                Text(
                  'XP',
                  style: AppTypography.labelSmall.copyWith(
                    color: colors.onSurfaceVariant,
                  ),
                ),
              ],
            ),
          ),
        ],
      ),
    );
  }
}

/// "CONSTITUTIONX · भारत का संविधान" beside the app's emblem.
class _BrandTitle extends StatelessWidget {
  const _BrandTitle();

  @override
  Widget build(BuildContext context) {
    final colors = AppColors.of(context);
    return Semantics(
      header: true,
      label: 'ConstitutionX, Home',
      excludeSemantics: true,
      child: Row(
        children: [
          Image.asset('assets/branding/emblem.png', width: 32, height: 32),
          const SizedBox(width: AppSpacing.xs),
          Flexible(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              mainAxisSize: MainAxisSize.min,
              children: [
                Text(
                  'CONSTITUTIONX',
                  overflow: TextOverflow.ellipsis,
                  style: AppTypography.labelLarge.copyWith(
                    color: colors.primary,
                    letterSpacing: 1.6,
                    fontWeight: FontWeight.w700,
                  ),
                ),
                Text(
                  'भारत का संविधान · Home',
                  overflow: TextOverflow.ellipsis,
                  style: AppTypography.labelSmall.copyWith(
                    color: colors.onSurfaceVariant,
                  ),
                ),
              ],
            ),
          ),
        ],
      ),
    );
  }
}

/// Looks like a search field and opens Constitution search (no AI involved).
class _SearchEntry extends StatelessWidget {
  const _SearchEntry();

  @override
  Widget build(BuildContext context) {
    final colors = AppColors.of(context);
    return Semantics(
      button: true,
      label: 'Search the Constitution',
      excludeSemantics: true,
      child: Material(
        color: colors.surface,
        borderRadius: BorderRadius.circular(AppRadius.md),
        child: InkWell(
          borderRadius: BorderRadius.circular(AppRadius.md),
          onTap: () => context.push(AppRoutes.constitutionSearch),
          child: Container(
            constraints: const BoxConstraints(
              minHeight: AppTouchTarget.minimum,
            ),
            padding: const EdgeInsets.symmetric(horizontal: AppSpacing.sm),
            decoration: BoxDecoration(
              borderRadius: BorderRadius.circular(AppRadius.md),
              border: Border.all(color: colors.hairline),
            ),
            child: Row(
              children: [
                Icon(Icons.search, color: colors.outline),
                const SizedBox(width: AppSpacing.xs),
                Expanded(
                  child: Text(
                    'Search Article 21, Fundamental Rights…',
                    overflow: TextOverflow.ellipsis,
                    style: AppTypography.bodySmall.copyWith(
                      color: colors.onSurfaceVariant,
                    ),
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

/// The Preamble's opening words, quoted from the official text, on the
/// parchment card with the saffron bar; opens the Constitution hub.
class _PreambleCard extends StatelessWidget {
  const _PreambleCard();

  @override
  Widget build(BuildContext context) {
    final colors = AppColors.of(context);
    return Container(
      padding: const EdgeInsets.all(AppSpacing.lg),
      decoration: BoxDecoration(
        color: colors.surfaceVariant,
        borderRadius: BorderRadius.circular(AppRadius.lg),
        border: Border.all(color: colors.hairline),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Wrap(
            spacing: AppSpacing.xs,
            runSpacing: AppSpacing.xxs,
            crossAxisAlignment: WrapCrossAlignment.center,
            children: [
              Container(
                padding: const EdgeInsets.symmetric(
                  horizontal: AppSpacing.xs,
                  vertical: AppSpacing.xxs,
                ),
                decoration: BoxDecoration(
                  color: colors.secondary.withValues(alpha: 0.12),
                  borderRadius: BorderRadius.circular(AppRadius.pill),
                ),
                child: Text(
                  'उद्देशिका • PREAMBLE',
                  style: AppTypography.labelSmall.copyWith(
                    color: colors.secondary,
                  ),
                ),
              ),
              Text(
                'Adopted 26 Nov 1949',
                style: AppTypography.labelSmall.copyWith(
                  color: colors.onSurfaceVariant,
                ),
              ),
            ],
          ),
          const SizedBox(height: AppSpacing.sm),
          Semantics(
            header: true,
            child: Text(
              'The Constitution of India',
              style: AppTypography.headlineMedium.copyWith(
                color: colors.primary,
              ),
            ),
          ),
          Text(
            '"WE, THE PEOPLE OF INDIA…"',
            style: AppTypography.titleMedium.copyWith(
              fontFamily: AppTypography.serif,
              fontStyle: FontStyle.italic,
              color: colors.secondary,
            ),
          ),
          const SizedBox(height: AppSpacing.sm),
          Container(
            padding: const EdgeInsets.all(AppSpacing.sm),
            decoration: BoxDecoration(
              color: colors.surface,
              borderRadius: BorderRadius.circular(AppRadius.sm),
              border: Border(
                left: BorderSide(color: colors.secondary, width: 3),
              ),
            ),
            child: Text(
              '…having solemnly resolved to constitute India into a '
              'SOVEREIGN SOCIALIST SECULAR DEMOCRATIC REPUBLIC and to secure '
              'to all its citizens: JUSTICE, social, economic and political…',
              style: AppTypography.bodyMedium.copyWith(color: colors.onSurface),
            ),
          ),
          const SizedBox(height: AppSpacing.md),
          SizedBox(
            width: double.infinity,
            child: FilledButton.icon(
              onPressed: () => context.go(AppRoutes.constitution),
              icon: const Icon(Icons.arrow_forward),
              label: const Text('Read the Constitution'),
            ),
          ),
        ],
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
              // saffron "Continue" action; the rest follow as quiet rows.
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

/// The main continue action: a navy card with a serif title and a saffron
/// action.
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
                      color: colors.heroAccent,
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
                    color: colors.heroAccent,
                    borderRadius: BorderRadius.circular(AppRadius.md),
                  ),
                  child: Row(
                    mainAxisSize: MainAxisSize.min,
                    children: [
                      Flexible(
                        child: Text(
                          'Continue',
                          style: AppTypography.labelLarge.copyWith(
                            color: colors.hero,
                          ),
                        ),
                      ),
                      const SizedBox(width: AppSpacing.xs),
                      Icon(
                        Icons.arrow_forward,
                        size: AppIconSize.sm,
                        color: colors.hero,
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
    void open(String route) =>
        route == AppRoutes.rolePlayList ||
            route == AppRoutes.scenarios ||
            route == AppRoutes.aiTeacher ||
            route == AppRoutes.videos
        ? context.push(route)
        : context.go(route);
    // Two columns as in the Samvidhan grid; one when the screen is narrow or
    // the text is enlarged, so no title is cut.
    return LayoutBuilder(
      builder: (context, constraints) {
        final scale = MediaQuery.textScalerOf(context).scale(1);
        final columns = constraints.maxWidth >= 340 && scale <= 1.3 ? 2 : 1;
        final width =
            (constraints.maxWidth - AppSpacing.sm * (columns - 1)) / columns;
        return Wrap(
          spacing: AppSpacing.sm,
          runSpacing: AppSpacing.sm,
          children: [
            for (final (icon, title, subtitle, route) in destinations)
              SizedBox(
                width: width,
                child: _DestinationTile(
                  icon: icon,
                  title: title,
                  subtitle: subtitle,
                  onTap: () => open(route),
                ),
              ),
          ],
        );
      },
    );
  }
}

class _DestinationTile extends StatelessWidget {
  const _DestinationTile({
    required this.icon,
    required this.title,
    required this.subtitle,
    required this.onTap,
  });

  final IconData icon;
  final String title;
  final String subtitle;
  final VoidCallback onTap;

  @override
  Widget build(BuildContext context) {
    final colors = AppColors.of(context);
    return AppCard(
      semanticLabel: '$title, $subtitle',
      onTap: onTap,
      child: ExcludeSemantics(
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            _DestinationIcon(icon: icon),
            const SizedBox(height: AppSpacing.xs),
            Text(
              title,
              style: AppTypography.titleMedium.copyWith(
                color: colors.onSurface,
              ),
            ),
            const SizedBox(height: AppSpacing.xxs),
            Text(
              subtitle,
              style: AppTypography.bodySmall.copyWith(
                color: colors.onSurfaceVariant,
              ),
            ),
            const SizedBox(height: AppSpacing.xs),
            Row(
              children: [
                Text(
                  'Open',
                  style: AppTypography.labelMedium.copyWith(
                    color: colors.secondary,
                  ),
                ),
                Icon(
                  Icons.arrow_forward,
                  size: AppIconSize.sm,
                  color: colors.secondary,
                ),
              ],
            ),
          ],
        ),
      ),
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
