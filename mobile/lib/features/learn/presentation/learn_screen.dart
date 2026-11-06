/// The Learn modules list — REQ-FE-003, REQ-FE-004, REQ-UIX-002, REQ-UIX-008,
/// REQ-UIX-009, REQ-PERF-002, REQ-PERF-003; ADR 0013 (Mobile, P6).
///
/// The screen switches exhaustively over [ViewState]. Initial renders nothing
/// and starts the first load after the first frame; Loading is a skeleton in
/// the list's geometry; Empty says no module is served yet, which is the true
/// state until modules are reviewed and verified; a retryable failure offers
/// "Try again", and one that cannot be retried on this list means the session
/// has ended, so it offers "Sign in" (ADR 0007, D13).
///
/// Each module shows its position, its title exactly as served — brackets
/// included (A2) — its topic and how many Articles it links. No module, count
/// or text is fabricated. The next page is asked for at about 70% scroll
/// depth; while it loads one skeleton row follows the list, and a failure
/// keeps every loaded row and offers an inline retry.
library;

import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';

import '../../../core/routing/app_router.dart';
import '../../../core/theme/app_colors.dart';
import '../../../core/theme/app_spacing.dart';
import '../../../shared/components/app_badge.dart';
import '../../../shared/components/app_button.dart';
import '../../../shared/components/app_card.dart';
import '../../../shared/components/app_section_header.dart';
import '../../../shared/components/app_empty_state.dart';
import '../../../shared/components/app_error_state.dart';
import '../../../shared/components/app_list_tile.dart';
import '../../../shared/components/app_skeleton.dart';
import '../../../shared/models/view_state.dart';
import '../../auth/application/auth_controller.dart';
import '../application/learn_controller.dart';
import '../application/learn_list.dart';
import '../domain/learn_module.dart';

class LearnScreen extends ConsumerStatefulWidget {
  const LearnScreen({super.key});

  @override
  ConsumerState<LearnScreen> createState() => _LearnScreenState();
}

class _LearnScreenState extends ConsumerState<LearnScreen> {
  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (!mounted) return;
      // The branch keeps its state while another tab is shown: a list already
      // loaded is not fetched again on return.
      if (ref.read(learnControllerProvider) is ViewInitial<LearnModuleList>) {
        ref.read(learnControllerProvider.notifier).load();
      }
    });
  }

  void _load() => ref.read(learnControllerProvider.notifier).load();

  void _signIn() => ref.read(authControllerProvider.notifier).endSession();

  @override
  Widget build(BuildContext context) {
    final state = ref.watch(learnControllerProvider);
    return Scaffold(
      appBar: AppBar(title: const Text('Learn')),
      body: SafeArea(
        // The entry and the section header scroll away with the list, so large
        // text never squeezes the modules out of view (REQ-A11Y-005).
        child: NestedScrollView(
          headerSliverBuilder: (context, _) => const [
            SliverToBoxAdapter(child: _ConstitutionEntry()),
            SliverToBoxAdapter(
              child: Padding(
                padding: EdgeInsets.fromLTRB(
                  AppSpacing.md,
                  AppSpacing.sm,
                  AppSpacing.md,
                  AppSpacing.xs,
                ),
                child: AppSectionHeader(
                  title: 'Guided lessons',
                  subtitle:
                      'Articles grouped for learning; not the official structure',
                ),
              ),
            ),
          ],
          body: _modules(state),
        ),
      ),
    );
  }

  Widget _modules(ViewState<LearnModuleList> state) {
    return switch (state) {
      ViewInitial<LearnModuleList>() => const SizedBox.shrink(),
      ViewLoading<LearnModuleList>() => const _LearnSkeleton(),
      ViewSuccess<LearnModuleList>(:final data) => _ModulesList(
        list: data,
        onLoadMore: () =>
            ref.read(learnControllerProvider.notifier).loadNextPage(),
        onSignIn: _signIn,
      ),
      ViewEmpty<LearnModuleList>() => AppEmptyState(
        icon: Icons.school_outlined,
        title: 'No modules yet',
        message:
            'Learn modules will appear here once they have been reviewed '
            'and verified against the source.',
        actionLabel: 'Check again',
        onAction: _load,
      ),
      ViewError<LearnModuleList>(:final message, retryable: true) =>
        AppErrorState(message: message, onRetry: _load),
      ViewError<LearnModuleList>(:final message) => AppErrorState(
        message: message,
        onRetry: _signIn,
        retryLabel: 'Sign in',
        retryIcon: Icons.login,
      ),
    };
  }
}

/// The way into the whole Constitution in its official structure (ADR 0019),
/// shown whatever state the guided lessons are in.
class _ConstitutionEntry extends StatelessWidget {
  const _ConstitutionEntry();

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context).textTheme;
    return Padding(
      padding: const EdgeInsets.fromLTRB(
        AppSpacing.md,
        AppSpacing.sm,
        AppSpacing.md,
        0,
      ),
      child: AppCard(
        semanticLabel: 'Read the Constitution',
        onTap: () => context.push(AppRoutes.constitution),
        child: Row(
          children: [
            const Icon(Icons.menu_book_outlined),
            const SizedBox(width: AppSpacing.sm),
            Expanded(
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Text('Read the Constitution', style: theme.titleMedium),
                  Text(
                    'The Preamble, every Part and Article, the Schedules and '
                    'Appendices, in printed order.',
                    style: theme.bodySmall,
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

class _LearnSkeleton extends StatelessWidget {
  const _LearnSkeleton();

  @override
  Widget build(BuildContext context) {
    return Semantics(
      label: 'Loading modules',
      child: ExcludeSemantics(
        child: ListView.builder(
          padding: const EdgeInsets.symmetric(vertical: AppSpacing.xs),
          itemCount: 6,
          itemBuilder: (context, index) => const Padding(
            padding: EdgeInsets.only(bottom: AppSpacing.xs),
            child: AppListItemSkeleton(),
          ),
        ),
      ),
    );
  }
}

/// How far down the list the next page is asked for (REQ-PERF-003).
@visibleForTesting
const modulesNextPageDepth = 0.7;

class _ModulesList extends StatefulWidget {
  const _ModulesList({
    required this.list,
    required this.onLoadMore,
    required this.onSignIn,
  });

  final LearnModuleList list;
  final VoidCallback onLoadMore;
  final VoidCallback onSignIn;

  @override
  State<_ModulesList> createState() => _ModulesListState();
}

class _ModulesListState extends State<_ModulesList> {
  final _scroll = ScrollController();

  @override
  void initState() {
    super.initState();
    _scroll.addListener(_maybeLoadMore);
    _checkAfterLayout();
  }

  @override
  void didUpdateWidget(_ModulesList old) {
    super.didUpdateWidget(old);
    _checkAfterLayout();
  }

  @override
  void dispose() {
    _scroll.dispose();
    super.dispose();
  }

  void _checkAfterLayout() =>
      WidgetsBinding.instance.addPostFrameCallback((_) => _maybeLoadMore());

  void _maybeLoadMore() {
    final list = widget.list;
    if (!mounted || !_scroll.hasClients) return;
    if (!list.hasNext || list.next is! ModulesNextPageIdle) return;
    final position = _scroll.position;
    if (position.pixels >= position.maxScrollExtent * modulesNextPageDepth) {
      widget.onLoadMore();
    }
  }

  @override
  Widget build(BuildContext context) {
    final LearnModuleList(:items, :next) = widget.list;
    final footer = switch (next) {
      ModulesNextPageIdle() => null,
      ModulesNextPageLoading() => Semantics(
        label: 'Loading more modules',
        child: const ExcludeSemantics(
          child: Padding(
            padding: EdgeInsets.only(bottom: AppSpacing.xs),
            child: AppListItemSkeleton(),
          ),
        ),
      ),
      ModulesNextPageFailed(:final message, :final retryable) => _PageFailed(
        message: message,
        actionLabel: retryable ? 'Try again' : 'Sign in',
        actionIcon: retryable ? Icons.refresh : Icons.login,
        onAction: retryable ? widget.onLoadMore : widget.onSignIn,
      ),
    };
    return ListView.builder(
      controller: _scroll,
      padding: const EdgeInsets.symmetric(vertical: AppSpacing.xs),
      itemCount: items.length + (footer == null ? 0 : 1),
      itemBuilder: (context, index) {
        if (index >= items.length) return footer!;
        final module = items[index];
        return Padding(
          key: ValueKey<String>(module.id),
          padding: const EdgeInsets.fromLTRB(
            AppSpacing.md,
            0,
            AppSpacing.md,
            AppSpacing.xs,
          ),
          // Pushed, so Back returns to this list as it was left.
          child: LearnModuleListItem(
            module: module,
            onTap: () => context.push(AppRoutes.learnModule(module.id)),
          ),
        );
      },
    );
  }
}

class _PageFailed extends StatelessWidget {
  const _PageFailed({
    required this.message,
    required this.actionLabel,
    required this.actionIcon,
    required this.onAction,
  });

  final String message;
  final String actionLabel;
  final IconData actionIcon;
  final VoidCallback onAction;

  @override
  Widget build(BuildContext context) {
    final colors = AppColors.of(context);
    return Padding(
      padding: const EdgeInsets.all(AppSpacing.md),
      child: Column(
        children: [
          Text(
            message,
            textAlign: TextAlign.center,
            style: Theme.of(
              context,
            ).textTheme.bodyMedium?.copyWith(color: colors.onSurfaceVariant),
          ),
          const SizedBox(height: AppSpacing.sm),
          AppButton(
            label: actionLabel,
            icon: actionIcon,
            variant: AppButtonVariant.secondary,
            onPressed: onAction,
          ),
        ],
      ),
    );
  }
}

/// One module row: no identifier and no raw enum reaches the screen
/// (REQ-UIX-002), and it reads as one sentence (REQ-A11Y-008).
@visibleForTesting
class LearnModuleListItem extends StatelessWidget {
  const LearnModuleListItem({required this.module, this.onTap, super.key});

  final LearnModuleSummary module;
  final VoidCallback? onTap;

  @override
  Widget build(BuildContext context) {
    final colors = AppColors.of(context);
    return AppCard(
      padding: EdgeInsets.zero,
      child: AppListTile(
        title: module.title,
        subtitle: _subtitle(module),
        onTap: onTap,
        semanticLabel: semanticLabelFor(module),
        trailing: module.verificationStatus.isAuthoritative
            ? const AppBadge(kind: AppBadgeKind.verifiedSource)
            : Text(
                module.verificationStatus.label,
                style: Theme.of(context).textTheme.labelSmall?.copyWith(
                  color: colors.onSurfaceVariant,
                ),
              ),
      ),
    );
  }

  static String articleCount(int count) =>
      count == 1 ? '1 Article' : '$count Articles';

  static String _subtitle(LearnModuleSummary module) => [
    ?module.displayPosition,
    ?module.topic,
    articleCount(module.articleCount),
  ].join(' · ');

  /// What a screen reader says for [module].
  static String semanticLabelFor(LearnModuleSummary module) => [
    ?module.displayPosition,
    module.title,
    ?module.topic,
    articleCount(module.articleCount),
    module.verificationStatus.label,
  ].join(', ');
}
