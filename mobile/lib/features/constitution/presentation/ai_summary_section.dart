/// "Summarize with AI" under an Article — its own labelled section, apart from
/// the official text and the reviewed explanation.
///
/// Nothing is requested until the reader taps the button. The language chip
/// row uses the device's summary language. Each state says what is true:
/// generating, the summary (with clauses the model did not cover listed, and
/// the source's own notices copied beside it), offline, the AI limit reached,
/// or the service unavailable — each with a retry, and a pointer to the
/// reviewed explanation when one is served.
library;

import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../../core/errors/app_error.dart';
import '../../../core/theme/app_colors.dart';
import '../../../core/theme/app_spacing.dart';
import '../application/constitution_controllers.dart';
import '../domain/article_summary.dart';
import 'reading_chrome.dart';

class AiSummarySection extends ConsumerWidget {
  const AiSummarySection({
    required this.articleId,
    this.hasExplanation = false,
    super.key,
  });

  /// The Article's id; the server summarises its canonical text.
  final String articleId;

  /// Whether a reviewed explanation is shown on the same screen.
  final bool hasExplanation;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final colors = AppColors.of(context);
    final theme = Theme.of(context).textTheme;
    final language = ref.watch(summaryLanguageProvider);
    final state = ref.watch(articleSummaryProvider(articleId));
    final controller = ref.read(articleSummaryProvider(articleId).notifier);
    void generate() => unawaited(controller.generate(language));
    return ReadingCard(
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          Row(
            children: [
              Icon(
                Icons.auto_awesome,
                size: AppIconSize.sm,
                color: colors.secondary,
              ),
              const SizedBox(width: AppSpacing.xs),
              Expanded(
                child: Semantics(
                  header: true,
                  child: Text(
                    'AI SUMMARY',
                    style: theme.labelSmall?.copyWith(
                      letterSpacing: 1.2,
                      color: colors.secondary,
                      fontWeight: FontWeight.w700,
                    ),
                  ),
                ),
              ),
            ],
          ),
          const SizedBox(height: AppSpacing.xxs),
          Text(
            'Generated only when you ask, from the official text above. '
            'It is not the official text and not reviewed.',
            style: theme.bodySmall?.copyWith(color: colors.onSurfaceVariant),
          ),
          const SizedBox(height: AppSpacing.sm),
          Wrap(
            spacing: AppSpacing.xs,
            runSpacing: AppSpacing.xs,
            children: [
              for (final option in SummaryLanguage.values)
                ChoiceChip(
                  label: Text(option.label),
                  selected: option == language,
                  onSelected: state is SummaryLoading
                      ? null
                      : (_) => unawaited(
                          ref
                              .read(summaryLanguageProvider.notifier)
                              .choose(option),
                        ),
                ),
            ],
          ),
          const SizedBox(height: AppSpacing.sm),
          switch (state) {
            SummaryIdle() => _GenerateButton(onPressed: generate),
            SummaryLoading() => const _Generating(),
            SummaryReady(:final summary) => Column(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: [
                _SummaryBody(summary: summary),
                if (summary.language != language) ...[
                  const SizedBox(height: AppSpacing.sm),
                  _GenerateButton(
                    onPressed: generate,
                    label: 'Summarize in ${language.label}',
                  ),
                ],
              ],
            ),
            SummaryFailed(:final error) => _Failure(
              error: error,
              hasExplanation: hasExplanation,
              onRetry: generate,
            ),
          },
        ],
      ),
    );
  }
}

class _GenerateButton extends StatelessWidget {
  const _GenerateButton({
    required this.onPressed,
    this.label = 'Summarize with AI',
  });

  final VoidCallback onPressed;
  final String label;

  @override
  Widget build(BuildContext context) {
    final colors = AppColors.of(context);
    return FilledButton.icon(
      style: FilledButton.styleFrom(
        backgroundColor: colors.hero,
        foregroundColor: colors.onHero,
        minimumSize: const Size.fromHeight(AppTouchTarget.minimum),
      ),
      onPressed: onPressed,
      icon: const Icon(Icons.auto_awesome),
      label: Text(label),
    );
  }
}

class _Generating extends StatelessWidget {
  const _Generating();

  @override
  Widget build(BuildContext context) => Semantics(
    liveRegion: true,
    label: 'Generating the summary',
    child: Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        const LinearProgressIndicator(),
        const SizedBox(height: AppSpacing.xs),
        Text(
          'Generating the summary… this can take up to a minute.',
          style: Theme.of(context).textTheme.bodySmall,
        ),
      ],
    ),
  );
}

class _Failure extends StatelessWidget {
  const _Failure({
    required this.error,
    required this.hasExplanation,
    required this.onRetry,
  });

  final AppError error;
  final bool hasExplanation;
  final VoidCallback onRetry;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context).textTheme;
    final message = switch (error.code) {
      AppErrorCode.offline =>
        "You're offline, so a summary can't be generated. The official text "
            'above is complete.',
      AppErrorCode.rateLimited =>
        "The AI summary limit has been reached for now. Try again later; the "
            'official text above is complete.',
      AppErrorCode.aiUpstreamTimeout =>
        'The summary took too long. Please try again.',
      _ =>
        'AI summaries are unavailable right now. The official text above is '
            'complete.',
    };
    return Semantics(
      liveRegion: true,
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          Text(message, style: theme.bodyMedium),
          if (hasExplanation) ...[
            const SizedBox(height: AppSpacing.xxs),
            Text(
              'The reviewed explanation above is available.',
              style: theme.bodySmall,
            ),
          ],
          const SizedBox(height: AppSpacing.xs),
          OutlinedButton.icon(
            onPressed: onRetry,
            icon: const Icon(Icons.refresh),
            label: const Text('Try again'),
          ),
        ],
      ),
    );
  }
}

class _SummaryBody extends StatelessWidget {
  const _SummaryBody({required this.summary});

  final ArticleSummary summary;

  @override
  Widget build(BuildContext context) {
    final colors = AppColors.of(context);
    final theme = Theme.of(context).textTheme;
    Widget part(String title, Widget child) => Padding(
      padding: const EdgeInsets.only(bottom: AppSpacing.sm),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Text(title, style: theme.titleSmall),
          const SizedBox(height: AppSpacing.xxs),
          child,
        ],
      ),
    );
    Widget bullets(List<String> items) => Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        for (final item in items) Text('• $item', style: theme.bodyMedium),
      ],
    );
    return SelectionArea(
      child: Container(
        padding: const EdgeInsets.only(left: AppSpacing.sm),
        decoration: BoxDecoration(
          border: Border(left: BorderSide(color: colors.secondary, width: 3)),
        ),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Text(
              summary.cached
                  ? '${summary.label} · saved earlier'
                  : summary.label,
              style: theme.labelSmall?.copyWith(color: colors.onSurfaceVariant),
            ),
            const SizedBox(height: AppSpacing.xs),
            part(
              'Main meaning',
              Text(summary.meaning, style: theme.bodyMedium),
            ),
            if (summary.concerns case final concerns?)
              part('Who it concerns', Text(concerns, style: theme.bodyMedium)),
            if (summary.conditions.isNotEmpty)
              part('Conditions', bullets(summary.conditions)),
            if (summary.exceptions.isNotEmpty)
              part(
                'Exceptions and qualifications',
                bullets(summary.exceptions),
              ),
            if (summary.clauses.isNotEmpty)
              part(
                'Clause by clause',
                bullets([
                  for (final c in summary.clauses) '${c.ref} ${c.summary}',
                ]),
              ),
            if (summary.unsummarisedClauses.isNotEmpty)
              part(
                'Not summarised',
                Text(
                  'Clauses ${summary.unsummarisedClauses.join(', ')} were not '
                  'covered by the summary. Read them in the official text above.',
                  style: theme.bodyMedium?.copyWith(color: colors.warning),
                ),
              ),
            if (summary.example case final example?)
              part(
                'Hypothetical example (not a real case)',
                Text(
                  example,
                  style: theme.bodyMedium?.copyWith(
                    fontStyle: FontStyle.italic,
                  ),
                ),
              ),
            if (summary.sourceNotices.isNotEmpty)
              part(
                'From the source notes (not generated)',
                bullets(summary.sourceNotices),
              ),
          ],
        ),
      ),
    );
  }
}
