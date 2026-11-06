/// One Article — REQ-FE-003, REQ-FE-004, REQ-UIX-002, REQ-UIX-008,
/// REQ-CNT-003, REQ-CNT-010; ADR 0012 (mobile contract); ADR 0007 (D13).
///
/// Shows the Article's number and title, its verification status (the
/// "Verified source" badge only for verified content), its official text as
/// printed through [OfficialTextView], and where that text comes from: the
/// source document, its authority, its version and the date it is in force
/// from. No identifier, raw status or reviewer detail is ever shown, and no
/// constitutional wording is written here.
///
/// The four states: Initial renders nothing and starts the load after the
/// first frame, as the list does; Loading is a skeleton in the final layout;
/// a retryable failure offers "Try again"; one that cannot be retried — an
/// Article the server does not serve — offers the way back to the screen
/// beneath it, "Back to Articles" unless the route names another (ADR 0007).
library;

import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';

import '../../../core/theme/app_colors.dart';
import '../../../core/theme/app_spacing.dart';
import '../../../shared/components/app_badge.dart';
import '../../../shared/components/app_error_state.dart';
import '../../../shared/components/app_section_header.dart';
import '../../../shared/components/app_skeleton.dart';
import '../../../shared/models/view_state.dart';
import '../../constitution/presentation/ai_summary_section.dart';
import '../../progress/domain/progress.dart';
import '../../progress/presentation/progress_panel.dart';
import '../application/article_detail_controller.dart';
import '../domain/article_detail.dart';
import 'official_text_view.dart';

class ArticleDetailScreen extends ConsumerStatefulWidget {
  const ArticleDetailScreen({
    required this.articleId,
    this.backLabel = 'Back to Articles',
    super.key,
  });

  /// From the route. Never rendered (REQ-UIX-002).
  final String articleId;

  /// The way back when the Article cannot be shown: the screen beneath it.
  final String backLabel;

  @override
  ConsumerState<ArticleDetailScreen> createState() =>
      _ArticleDetailScreenState();
}

class _ArticleDetailScreenState extends ConsumerState<ArticleDetailScreen> {
  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (mounted) _load();
    });
  }

  void _load() => ref
      .read(articleDetailControllerProvider(widget.articleId).notifier)
      .load();

  /// Back to the screen beneath, with its state and scroll position as the
  /// reader left them. Each route to this screen is a child of the screen it
  /// was opened from, so that screen is beneath it, even after a deep link.
  void _back() => context.pop();

  @override
  Widget build(BuildContext context) {
    final state = ref.watch(articleDetailControllerProvider(widget.articleId));
    return Scaffold(
      appBar: AppBar(
        title: Text(switch (state) {
          ViewSuccess<ArticleDetail>(:final data) => data.displayReference,
          _ => 'Article',
        }),
      ),
      body: SafeArea(
        child: switch (state) {
          ViewInitial<ArticleDetail>() => const SizedBox.shrink(),
          ViewLoading<ArticleDetail>() => const _ArticleDetailSkeleton(),
          ViewSuccess<ArticleDetail>(:final data) => _ArticleDetailBody(
            article: data,
          ),
          // Not served: never shown, so no retry can help (ADR 0012).
          ViewEmpty<ArticleDetail>() => const SizedBox.shrink(),
          ViewError<ArticleDetail>(:final message, retryable: true) =>
            AppErrorState(message: message, onRetry: _load),
          ViewError<ArticleDetail>(:final message) => AppErrorState(
            message: message,
            onRetry: _back,
            retryLabel: widget.backLabel,
            retryIcon: Icons.arrow_back,
          ),
        },
      ),
    );
  }
}

class _ArticleDetailBody extends StatelessWidget {
  const _ArticleDetailBody({required this.article});

  final ArticleDetail article;

  @override
  Widget build(BuildContext context) {
    final colors = AppColors.of(context);
    final textTheme = Theme.of(context).textTheme;
    final status = article.verificationStatus;
    final officialText = article.officialText;
    return SingleChildScrollView(
      padding: const EdgeInsets.all(AppSpacing.md),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Text(
            article.part == null
                ? article.displayReference
                : '${article.displayReference} · ${article.part}',
            style: textTheme.labelLarge?.copyWith(color: colors.primary),
          ),
          const SizedBox(height: AppSpacing.xxs),
          Semantics(
            header: true,
            child: Text(article.title, style: textTheme.headlineSmall),
          ),
          const SizedBox(height: AppSpacing.xs),
          if (status.isAuthoritative)
            const AppBadge(kind: AppBadgeKind.verifiedSource)
          else
            Text(
              status.label,
              style: textTheme.labelMedium?.copyWith(
                color: colors.onSurfaceVariant,
              ),
            ),
          const SizedBox(height: AppSpacing.lg),
          if (officialText != null)
            OfficialTextView(text: officialText)
          else
            Text(
              'The official text of this Article is not available yet.',
              style: textTheme.bodyLarge?.copyWith(
                color: colors.onSurfaceVariant,
              ),
            ),
          const SizedBox(height: AppSpacing.lg),
          // Only after a tap; the official text above is untouched.
          if (officialText != null) ...[
            AiSummarySection(articleId: article.id),
            const SizedBox(height: AppSpacing.lg),
          ],
          ProgressPanel(
            item: ContentKey(ProgressContent.article, article.id),
            noun: 'Article',
          ),
          const SizedBox(height: AppSpacing.lg),
          _Provenance(source: article.source),
        ],
      ),
    );
  }
}

/// Where the text comes from (section 12), in words a reader can use.
class _Provenance extends StatelessWidget {
  const _Provenance({required this.source});

  final ArticleSource source;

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
        Text('Version: ${_version(source.version)}', style: detail),
        if (effective != null)
          Text('In force from: ${humanDate(effective)}', style: detail),
      ],
    );
  }

  static final _isoDate = RegExp(r'^(\d{4})-(\d{2})-(\d{2})$');

  /// A dated version reads as a date; any other version is shown as served.
  static String _version(String version) {
    final match = _isoDate.firstMatch(version);
    if (match == null) return version;
    final [year, month, day] = [
      for (final group in [1, 2, 3]) int.parse(match[group]!),
    ];
    if (month < 1 || month > 12) return version;
    return humanDate(DateTime.utc(year, month, day));
  }
}

const _months = [
  'January',
  'February',
  'March',
  'April',
  'May',
  'June',
  'July',
  'August',
  'September',
  'October',
  'November',
  'December',
];

/// A calendar date as words, e.g. "1 May 2026".
@visibleForTesting
String humanDate(DateTime date) =>
    '${date.day} ${_months[date.month - 1]} ${date.year}';

/// The loading skeleton, in the layout the Article takes: reference, title,
/// badge, then paragraphs (REQ-UIX-008).
class _ArticleDetailSkeleton extends StatelessWidget {
  const _ArticleDetailSkeleton();

  @override
  Widget build(BuildContext context) {
    return Semantics(
      label: 'Loading Article',
      child: ExcludeSemantics(
        child: SingleChildScrollView(
          padding: const EdgeInsets.all(AppSpacing.md),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              const AppSkeleton(height: 14, width: 120),
              const SizedBox(height: AppSpacing.xs),
              const AppSkeleton(height: 28),
              const SizedBox(height: AppSpacing.xs),
              const AppSkeleton(height: 24, width: 132),
              const SizedBox(height: AppSpacing.lg),
              for (var line = 0; line < 8; line++) ...[
                AppSkeleton(height: 16, width: line.isOdd ? 240 : null),
                const SizedBox(height: AppSpacing.sm),
              ],
            ],
          ),
        ),
      ),
    );
  }
}
