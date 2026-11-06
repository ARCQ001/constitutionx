/// One Learn module — REQ-FE-003, REQ-FE-004, REQ-UIX-002, REQ-UIX-008,
/// REQ-CNT-003; ADR 0013 (Mobile, A2, A5, P3, P6).
///
/// Shows the module's position and topic, its title exactly as served, its
/// verification status, any authored objective and body, its linked Articles,
/// and the source it was taken from. A null objective or body is not shown at
/// all (P3): nothing is written in its place. A linked Article opens the
/// existing Article detail, and Back returns here, then to Learn (P6).
///
/// The four states: Initial renders nothing and starts the load after the
/// first frame; Loading is a skeleton in the final layout; a retryable failure
/// offers "Try again"; one that cannot be retried — a module the server does
/// not serve — offers "Back to Learn" (A5; ADR 0007).
library;

import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';

import '../../../core/routing/app_router.dart';
import '../../../core/theme/app_colors.dart';
import '../../../core/theme/app_spacing.dart';
import '../../../shared/components/app_badge.dart';
import '../../../shared/components/app_card.dart';
import '../../../shared/components/app_error_state.dart';
import '../../../shared/components/app_list_tile.dart';
import '../../../shared/components/app_section_header.dart';
import '../../../shared/components/app_skeleton.dart';
import '../../../shared/formatting/dates.dart';
import '../../../shared/models/view_state.dart';
import '../../progress/domain/progress.dart';
import '../../progress/presentation/progress_panel.dart';
import '../application/learn_module_controller.dart';
import '../domain/learn_module.dart';
import 'lesson_body.dart';

class LearnModuleScreen extends ConsumerStatefulWidget {
  const LearnModuleScreen({required this.moduleId, super.key});

  /// From the route. Never rendered (REQ-UIX-002).
  final String moduleId;

  @override
  ConsumerState<LearnModuleScreen> createState() => _LearnModuleScreenState();
}

class _LearnModuleScreenState extends ConsumerState<LearnModuleScreen> {
  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (mounted) _load();
    });
  }

  void _load() =>
      ref.read(learnModuleControllerProvider(widget.moduleId).notifier).load();

  /// Back to Learn. The route is a child of Learn, so the list is always
  /// beneath it, even after a deep link.
  void _backToLearn() => context.pop();

  @override
  Widget build(BuildContext context) {
    final state = ref.watch(learnModuleControllerProvider(widget.moduleId));
    return Scaffold(
      appBar: AppBar(
        title: Text(switch (state) {
          ViewSuccess<LearnModuleDetail>(:final data) =>
            data.displayPosition ?? 'Module',
          _ => 'Module',
        }),
      ),
      body: SafeArea(
        child: switch (state) {
          ViewInitial<LearnModuleDetail>() => const SizedBox.shrink(),
          ViewLoading<LearnModuleDetail>() => const _ModuleSkeleton(),
          ViewSuccess<LearnModuleDetail>(:final data) => _ModuleBody(
            module: data,
            // The canonical Article route, pushed above the shell: Back
            // returns here (P6).
            onOpenArticle: (article) => context.push(
              AppRoutes.article(article.id),
              extra: ArticleOrigin.learnModule,
            ),
          ),
          // Not served: never shown, so no retry can help (A5).
          ViewEmpty<LearnModuleDetail>() => const SizedBox.shrink(),
          ViewError<LearnModuleDetail>(:final message, retryable: true) =>
            AppErrorState(message: message, onRetry: _load),
          ViewError<LearnModuleDetail>(:final message) => AppErrorState(
            message: message,
            onRetry: _backToLearn,
            retryLabel: 'Back to Learn',
            retryIcon: Icons.arrow_back,
          ),
        },
      ),
    );
  }
}

class _ModuleBody extends StatelessWidget {
  const _ModuleBody({required this.module, required this.onOpenArticle});

  final LearnModuleDetail module;
  final ValueChanged<LinkedArticle> onOpenArticle;

  @override
  Widget build(BuildContext context) {
    final colors = AppColors.of(context);
    final textTheme = Theme.of(context).textTheme;
    final status = module.verificationStatus;
    final eyebrow = [?module.displayPosition, ?module.topic].join(' · ');
    final objective = module.objective;
    final body = module.body;
    return ListView(
      padding: const EdgeInsets.all(AppSpacing.md),
      children: [
        if (eyebrow.isNotEmpty)
          Text(
            eyebrow,
            style: textTheme.labelLarge?.copyWith(color: colors.primary),
          ),
        const SizedBox(height: AppSpacing.xxs),
        Semantics(
          header: true,
          child: Text(module.title, style: textTheme.headlineSmall),
        ),
        const SizedBox(height: AppSpacing.xs),
        Align(
          alignment: AlignmentDirectional.centerStart,
          child: status.isAuthoritative
              ? const AppBadge(kind: AppBadgeKind.verifiedSource)
              : Text(
                  status.label,
                  style: textTheme.labelMedium?.copyWith(
                    color: colors.onSurfaceVariant,
                  ),
                ),
        ),
        if (objective != null) ...[
          const SizedBox(height: AppSpacing.lg),
          const AppSectionHeader(title: 'Objective'),
          const SizedBox(height: AppSpacing.xs),
          Text(objective, style: textTheme.bodyLarge),
        ],
        if (body != null) ...[
          const SizedBox(height: AppSpacing.lg),
          LessonBody(body: body),
        ],
        const SizedBox(height: AppSpacing.lg),
        AppSectionHeader(
          title: 'Articles in this module',
          subtitle: module.articles.isEmpty
              ? null
              : _articleCount(module.articles.length),
        ),
        const SizedBox(height: AppSpacing.xs),
        if (module.articles.isEmpty)
          Text(
            'No verified Articles are linked to this module yet.',
            style: textTheme.bodyLarge?.copyWith(
              color: colors.onSurfaceVariant,
            ),
          )
        else
          for (final article in module.articles)
            Padding(
              padding: const EdgeInsets.only(bottom: AppSpacing.xs),
              child: LinkedArticleItem(
                article: article,
                onTap: () => onOpenArticle(article),
              ),
            ),
        const SizedBox(height: AppSpacing.lg),
        ProgressPanel(
          item: ContentKey(ProgressContent.learnModule, module.id),
          noun: 'module',
        ),
        const SizedBox(height: AppSpacing.lg),
        _ModuleProvenance(source: module.source),
      ],
    );
  }

  static String _articleCount(int count) =>
      count == 1 ? '1 Article' : '$count Articles';
}

/// One linked Article: "Article 31A", its title, and its Part.
@visibleForTesting
class LinkedArticleItem extends StatelessWidget {
  const LinkedArticleItem({required this.article, this.onTap, super.key});

  final LinkedArticle article;
  final VoidCallback? onTap;

  @override
  Widget build(BuildContext context) {
    final subtitle = article.part == null
        ? article.displayReference
        : '${article.displayReference} · ${article.part}';
    return AppCard(
      padding: EdgeInsets.zero,
      child: AppListTile(
        title: article.title,
        subtitle: subtitle,
        onTap: onTap,
        trailing: const Icon(Icons.chevron_right),
        semanticLabel:
            '${article.displayReference}, ${article.title}. Opens the Article.',
      ),
    );
  }
}

/// Where the module comes from (section 12), in words a reader can use.
class _ModuleProvenance extends StatelessWidget {
  const _ModuleProvenance({required this.source});

  final ModuleSource source;

  @override
  Widget build(BuildContext context) {
    final colors = AppColors.of(context);
    final textTheme = Theme.of(context).textTheme;
    final detail = textTheme.bodyMedium?.copyWith(
      color: colors.onSurfaceVariant,
    );
    final effective = source.effectiveDate;
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        const AppSectionHeader(title: 'Source'),
        const SizedBox(height: AppSpacing.xs),
        Text(source.document, style: textTheme.titleSmall),
        const SizedBox(height: AppSpacing.xxs),
        Text(source.authority, style: detail),
        Text('Version: ${humanVersion(source.version)}', style: detail),
        if (effective != null)
          Text('In force from: ${humanDate(effective)}', style: detail),
      ],
    );
  }
}

/// The loading skeleton, in the module's layout (REQ-UIX-008).
class _ModuleSkeleton extends StatelessWidget {
  const _ModuleSkeleton();

  @override
  Widget build(BuildContext context) {
    return Semantics(
      label: 'Loading module',
      child: ExcludeSemantics(
        child: ListView(
          padding: const EdgeInsets.all(AppSpacing.md),
          children: [
            const AppSkeleton(height: 14, width: 160),
            const SizedBox(height: AppSpacing.xs),
            const AppSkeleton(height: 28),
            const SizedBox(height: AppSpacing.xs),
            const AppSkeleton(height: 24, width: 132),
            const SizedBox(height: AppSpacing.lg),
            for (var row = 0; row < 4; row++) ...[
              const AppListItemSkeleton(),
              const SizedBox(height: AppSpacing.xs),
            ],
          ],
        ),
      ),
    );
  }
}
