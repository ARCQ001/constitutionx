/// Articles list — the Phase 1 four-state screen.
///
/// REQ-FE-003 / REQ-FE-004: the screen switches exhaustively over [ViewState],
/// and every branch is visually implemented and covered by a widget test.
/// [ViewInitial] is deliberately distinct from [ViewLoading] — it renders
/// nothing and triggers the first load.
///
/// Phase 1 binds a repository that returns no Articles, so this screen honestly
/// shows its empty state until Phase 5 supplies the API. No Article is
/// fabricated to make the screen look populated (REQ-AGT-003, section 41.5).
///
/// Phase 4 adds the session's two actions: "Sign in" on an error that cannot
/// be retried (ADR 0007, D13), and "Sign out" in the app bar, after a
/// confirmation (D14). Both read the auth controller only when tapped.
library;

import 'package:flutter/foundation.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';

import '../../../core/routing/app_router.dart';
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
    final confirmed = await AppDialog.show(
      context,
      title: 'Sign out?',
      message: "You'll need to sign in again to use ConstitutionX.",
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
          ViewInitial<List<ArticleSummary>>() => const SizedBox.shrink(),
          ViewLoading<List<ArticleSummary>>() => const _ArticlesSkeleton(),
          ViewSuccess<List<ArticleSummary>>(:final data) => _ArticlesList(
            articles: data,
          ),
          ViewEmpty<List<ArticleSummary>>() => AppEmptyState(
            icon: Icons.menu_book_outlined,
            title: 'No Articles yet',
            message:
                'Articles will appear here once the constitutional text has '
                'been loaded and verified.',
            actionLabel: 'Check again',
            onAction: () =>
                ref.read(articlesControllerProvider.notifier).load(),
          ),
          ViewError<List<ArticleSummary>>(:final message, retryable: true) =>
            AppErrorState(
              message: message,
              onRetry: () =>
                  ref.read(articlesControllerProvider.notifier).load(),
            ),
          // Retrying cannot help, and on this list that means the session has
          // ended: the next action is to sign in again (ADR 0007, D13).
          ViewError<List<ArticleSummary>>(:final message) => AppErrorState(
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

class _ArticlesList extends StatelessWidget {
  const _ArticlesList({required this.articles});

  final List<ArticleSummary> articles;

  @override
  Widget build(BuildContext context) {
    // REQ-PERF-002: builder-based, so only visible rows are built and the
    // whole dataset is never materialised into widgets.
    return ListView.builder(
      padding: const EdgeInsets.symmetric(vertical: AppSpacing.xs),
      itemCount: articles.length,
      itemBuilder: (context, index) {
        final article = articles[index];
        return RepaintBoundary(
          key: ValueKey<String>(article.id),
          child: Padding(
            padding: const EdgeInsets.fromLTRB(
              AppSpacing.md,
              0,
              AppSpacing.md,
              AppSpacing.xs,
            ),
            child: ArticleListItem(article: article),
          ),
        );
      },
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
