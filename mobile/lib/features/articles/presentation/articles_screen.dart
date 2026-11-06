/// Articles list — the Phase 1 four-state screen.
///
/// REQ-FE-003 / REQ-FE-004: the screen switches exhaustively over [ViewState],
/// and every branch is visually implemented and covered by a widget test.
/// [ViewInitial] is deliberately distinct from [ViewLoading] — it renders
/// nothing and triggers the first load.
///
/// No Article is fabricated to make the screen look populated (REQ-AGT-003,
/// section 41.5): until verified Articles are served, it shows its empty state.
///
/// Phase 5 pages through the list (REQ-PERF-003): the next page is asked for
/// at about 70% scroll depth, while it loads one skeleton row follows the list,
/// and a failure keeps every loaded row and offers an inline retry. A row opens
/// its Article.
///
/// Phase 4 adds the session's two actions: "Sign in" on an error that cannot
/// be retried (ADR 0007, D13), and "Sign out" in the app bar, after a
/// confirmation (D14). Both read the auth controller only when tapped.
library;

import 'package:flutter/foundation.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';

import '../../../core/cache/local_user_data.dart';
import '../../../core/routing/app_router.dart';
import '../../../core/security/session_owner.dart';
import '../../../core/theme/app_colors.dart';
import '../../../core/theme/app_spacing.dart';
import '../../../shared/components/app_badge.dart';
import '../../../shared/components/app_button.dart';
import '../../../shared/components/app_card.dart';
import '../../../shared/components/app_empty_state.dart';
import '../../../shared/components/app_error_state.dart';
import '../../../shared/components/app_list_tile.dart';
import '../../../shared/components/app_overlays.dart';
import '../../../shared/components/app_skeleton.dart';
import '../../../shared/models/view_state.dart';
import '../../auth/application/auth_controller.dart';
import '../application/articles_controller.dart';
import '../application/articles_list.dart';
import '../domain/article_summary.dart';

class ArticlesScreen extends ConsumerStatefulWidget {
  const ArticlesScreen({super.key});

  @override
  ConsumerState<ArticlesScreen> createState() => _ArticlesScreenState();
}

class _ArticlesScreenState extends ConsumerState<ArticlesScreen> {
  /// A sign-out is out; its action stays disabled until it ends (S10-D4).
  var _signingOut = false;

  @override
  void initState() {
    super.initState();
    // Kicked off after the first frame so the screen paints immediately and
    // the skeleton is visible within the 400 ms budget (section 30.1).
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (mounted) ref.read(articlesControllerProvider.notifier).load();
    });
  }

  Future<void> _signOut() async {
    // Read now, so the warning reflects what would be discarded at this
    // moment (REQ-CACHE-007, REQ-CACHE-010).
    final unsynced = await unsyncedNow(
      ref.read(localUserDataProvider),
      ref.read(sessionOwnerProvider)(),
    );
    if (!mounted) return;
    final confirmed = await AppDialog.show(
      context,
      title: 'Sign out?',
      message: signOutMessage(unsynced),
      confirmLabel: 'Sign out',
      cancelLabel: 'Cancel',
    );
    if (confirmed != true || !mounted) return;
    setState(() => _signingOut = true);
    try {
      await ref.read(authControllerProvider.notifier).signOut();
    } finally {
      // Normally the guard has left this screen by now.
      if (mounted) setState(() => _signingOut = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final state = ref.watch(articlesControllerProvider);
    return Scaffold(
      appBar: AppBar(
        title: const Text('Articles'),
        actions: [
          // The only way into the component gallery on a device. REQ-DS-006
          // wants it used for visual review at each phase gate, which needs a
          // reachable entry point. Debug builds only, like the route itself
          // (REQ-ENV-003).
          if (kDebugMode)
            AppIconButton(
              icon: Icons.palette_outlined,
              semanticLabel: 'Open component gallery',
              onPressed: () => context.push(AppRoutes.gallery),
            ),
          AppIconButton(
            icon: Icons.logout,
            semanticLabel: 'Sign out',
            onPressed: _signingOut ? null : _signOut,
          ),
        ],
      ),
      body: SafeArea(
        child: switch (state) {
          ViewInitial<ArticleList>() => const SizedBox.shrink(),
          ViewLoading<ArticleList>() => const _ArticlesSkeleton(),
          ViewSuccess<ArticleList>(:final data) => _ArticlesList(
            list: data,
            onLoadMore: () =>
                ref.read(articlesControllerProvider.notifier).loadNextPage(),
            onSignIn: () =>
                ref.read(authControllerProvider.notifier).endSession(),
          ),
          ViewEmpty<ArticleList>() => AppEmptyState(
            icon: Icons.menu_book_outlined,
            title: 'No Articles yet',
            message:
                'Articles will appear here once the constitutional text has '
                'been loaded and verified.',
            actionLabel: 'Check again',
            onAction: () =>
                ref.read(articlesControllerProvider.notifier).load(),
          ),
          ViewError<ArticleList>(:final message, retryable: true) =>
            AppErrorState(
              message: message,
              onRetry: () =>
                  ref.read(articlesControllerProvider.notifier).load(),
            ),
          // Retrying cannot help, and on this list that means the session has
          // ended: the next action is to sign in again (ADR 0007, D13).
          ViewError<ArticleList>(:final message) => AppErrorState(
            message: message,
            onRetry: () =>
                ref.read(authControllerProvider.notifier).endSession(),
            retryLabel: 'Sign in',
            retryIcon: Icons.login,
          ),
        },
      ),
    );
  }
}

/// The loading skeleton. Matches the real list geometry so nothing shifts when
/// content arrives (REQ-UIX-008).
class _ArticlesSkeleton extends StatelessWidget {
  const _ArticlesSkeleton();

  @override
  Widget build(BuildContext context) {
    return Semantics(
      label: 'Loading Articles',
      child: ListView.builder(
        padding: const EdgeInsets.symmetric(vertical: AppSpacing.xs),
        itemCount: 6,
        itemBuilder: (context, index) => const Padding(
          padding: EdgeInsets.only(bottom: AppSpacing.xs),
          child: AppListItemSkeleton(),
        ),
      ),
    );
  }
}

/// How far down the list the next page is asked for (REQ-PERF-003: "about
/// 70% scroll depth"), as a share of the scrollable extent.
@visibleForTesting
const nextPageDepth = 0.7;

class _ArticlesList extends StatefulWidget {
  const _ArticlesList({
    required this.list,
    required this.onLoadMore,
    required this.onSignIn,
  });

  final ArticleList list;
  final VoidCallback onLoadMore;
  final VoidCallback onSignIn;

  @override
  State<_ArticlesList> createState() => _ArticlesListState();
}

class _ArticlesListState extends State<_ArticlesList> {
  final _scroll = ScrollController();

  /// Each row's widget, by Article id. Handing the list the same widget again
  /// lets Flutter skip that row entirely, so appending a page builds only the
  /// new rows: a parent rebuild does not redraw the list (section 30.2).
  final _rows = <String, (ArticleSummary, Widget)>{};

  @override
  void initState() {
    super.initState();
    _scroll.addListener(_maybeLoadMore);
    _checkAfterLayout();
  }

  @override
  void didUpdateWidget(_ArticlesList old) {
    super.didUpdateWidget(old);
    _checkAfterLayout();
  }

  @override
  void dispose() {
    _scroll.dispose();
    super.dispose();
  }

  /// A list too short to scroll, or already past the depth when a page lands,
  /// sends no scroll event: so look again once it is laid out.
  void _checkAfterLayout() =>
      WidgetsBinding.instance.addPostFrameCallback((_) => _maybeLoadMore());

  void _maybeLoadMore() {
    final list = widget.list;
    if (!mounted || !_scroll.hasClients) return;
    if (!list.hasNext || list.next is! NextPageIdle) return;
    final position = _scroll.position;
    if (position.pixels >= position.maxScrollExtent * nextPageDepth) {
      widget.onLoadMore();
    }
  }

  Widget _row(ArticleSummary article) {
    final cached = _rows[article.id];
    if (cached != null && cached.$1 == article) return cached.$2;
    final row = RepaintBoundary(
      key: ValueKey<String>(article.id),
      child: Padding(
        padding: const EdgeInsets.fromLTRB(
          AppSpacing.md,
          0,
          AppSpacing.md,
          AppSpacing.xs,
        ),
        // Pushed, so Back returns to this list as it was left.
        child: ArticleListItem(
          article: article,
          onTap: () => context.push(AppRoutes.article(article.id)),
        ),
      ),
    );
    _rows[article.id] = (article, row);
    return row;
  }

  @override
  Widget build(BuildContext context) {
    final ArticleList(:items, :next) = widget.list;
    final footer = switch (next) {
      NextPageIdle() => null,
      NextPageLoading() => const _NextPageLoading(),
      NextPageFailed(:final message, :final retryable) => _NextPageFailed(
        message: message,
        actionLabel: retryable ? 'Try again' : 'Sign in',
        actionIcon: retryable ? Icons.refresh : Icons.login,
        // Retrying cannot help a page that is not retryable either: on this
        // list that means signing in again (ADR 0007, D13).
        onAction: retryable ? widget.onLoadMore : widget.onSignIn,
      ),
    };
    // REQ-PERF-002: builder-based, so only visible rows are built and the
    // whole dataset is never materialised into widgets.
    return ListView.builder(
      controller: _scroll,
      padding: const EdgeInsets.symmetric(vertical: AppSpacing.xs),
      itemCount: items.length + (footer == null ? 0 : 1),
      itemBuilder: (context, index) =>
          index < items.length ? _row(items[index]) : footer!,
    );
  }
}

/// One skeleton row after the list while the next page loads (REQ-UIX-008).
class _NextPageLoading extends StatelessWidget {
  const _NextPageLoading();

  @override
  Widget build(BuildContext context) => Semantics(
    label: 'Loading more Articles',
    child: const Padding(
      padding: EdgeInsets.only(bottom: AppSpacing.xs),
      child: AppListItemSkeleton(),
    ),
  );
}

/// The next page failed: the message and one action, below the loaded rows.
class _NextPageFailed extends StatelessWidget {
  const _NextPageFailed({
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

/// One Article row.
///
/// REQ-UIX-002: no identifier and no raw enum reaches the screen — the row
/// shows "Article 21", its title, its Part, and a human status badge.
@visibleForTesting
class ArticleListItem extends StatelessWidget {
  const ArticleListItem({required this.article, this.onTap, super.key});

  final ArticleSummary article;
  final VoidCallback? onTap;

  @override
  Widget build(BuildContext context) {
    final colors = AppColors.of(context);
    return AppCard(
      padding: EdgeInsets.zero,
      child: AppListTile(
        title: article.title,
        subtitle: article.part == null
            ? article.displayReference
            : '${article.displayReference} · ${article.part}',
        onTap: onTap,
        // Reads as one sentence rather than four fragments (REQ-A11Y-008).
        semanticLabel: _semanticLabel(article),
        trailing: article.verificationStatus.isAuthoritative
            ? const AppBadge(kind: AppBadgeKind.verifiedSource)
            : Text(
                article.verificationStatus.label,
                style: Theme.of(context).textTheme.labelSmall?.copyWith(
                  color: colors.onSurfaceVariant,
                ),
              ),
      ),
    );
  }

  static String _semanticLabel(ArticleSummary article) {
    final part = article.part == null ? '' : ', ${article.part}';
    return '${article.displayReference}, ${article.title}$part, '
        '${article.verificationStatus.label}';
  }
}
