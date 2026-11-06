/// One Article, for reading — Learn, ADR 0019; REQ-A11Y-003/004.
///
/// Visibly separate, in this order:
///
/// 1. **Official text** — exactly as printed, with its nesting and its notes;
///    where the edition omits the Article, the omission and the source's own
///    note recording it (never invented text).
/// 2. **Source** — the edition, PDF pages (a printed page number only where the
///    page prints one), both titles where the contents and the body differ, and
///    any check against the page image still pending.
/// 3. **Explanation** — reviewed learning content, labelled as such, with its
///    hypothetical example labelled; or a plain statement that none is
///    reviewed yet (for an omitted Article, that none is written). Never mixed
///    into the official text.
/// 4. **AI summary** — only after the reader taps "Summarize with AI";
///    labelled as generated, never mixed with the two above.
/// 5. Provisions the text mentions, the progress panel (completing is an
///    explicit action; opening records nothing but "started"), and the
///    previous and next Articles in printed order.
///
/// The reader keeps its scroll position per user and restores it when the
/// Article is opened again, after a restart too. Text size is the reader's
/// choice (A− / A+), remembered on the device.
library;

import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../../core/errors/app_error.dart';
import '../../../core/theme/app_colors.dart';
import '../../../core/theme/app_spacing.dart';
import '../../../shared/components/app_card.dart';
import '../../../shared/components/app_error_state.dart';
import '../../../shared/components/app_overlays.dart';
import '../../../shared/components/app_section_header.dart';
import '../../../shared/models/view_state.dart';
import '../../progress/domain/progress.dart';
import '../../progress/presentation/progress_panel.dart';
import '../application/constitution_controllers.dart';
import '../data/constitution_repository.dart';
import '../domain/constitution.dart';
import 'ai_summary_section.dart';
import 'constitution_text_view.dart';
import 'constitution_widgets.dart';
import 'reading_chrome.dart';
import 'structure_view.dart';

class ReaderScreen extends ConsumerStatefulWidget {
  const ReaderScreen({required this.articleId, super.key});

  final String articleId;

  @override
  ConsumerState<ReaderScreen> createState() => _ReaderScreenState();
}

class _ReaderScreenState extends ConsumerState<ReaderScreen> {
  final _scroll = ScrollController();
  String? _label;
  bool _restored = false;

  String get _key => 'article:${widget.articleId}';

  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (!mounted) return;
      unawaited(
        ref.read(readingControllerProvider(widget.articleId).notifier).load(),
      );
      if (ref.read(bookmarksControllerProvider) is ViewInitial) {
        unawaited(ref.read(bookmarksControllerProvider.notifier).load());
      }
    });
  }

  /// The router can reuse this screen for another Article (a `go` between two
  /// Articles' routes): the old place is saved, and the new Article is loaded
  /// and its own place restored, or the screen would stay blank.
  @override
  void didUpdateWidget(ReaderScreen oldWidget) {
    super.didUpdateWidget(oldWidget);
    if (oldWidget.articleId == widget.articleId) return;
    _savePosition(key: 'article:${oldWidget.articleId}');
    _label = null;
    _restored = false;
    if (_scroll.hasClients) _scroll.jumpTo(0);
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (!mounted) return;
      unawaited(
        ref.read(readingControllerProvider(widget.articleId).notifier).load(),
      );
    });
  }

  @override
  void dispose() {
    _savePosition();
    _scroll.dispose();
    super.dispose();
  }

  void _savePosition({String? key}) {
    final label = _label;
    if (label == null || !_scroll.hasClients) return;
    unawaited(
      ref
          .read(readingPositionsProvider)
          .save(key ?? _key, label, _scroll.offset),
    );
  }

  Future<void> _restore() async {
    if (_restored) return;
    _restored = true;
    final offset = await ref.read(readingPositionsProvider).offsetFor(_key);
    if (!mounted || offset <= 0) return;
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (_scroll.hasClients) {
        _scroll.jumpTo(offset.clamp(0, _scroll.position.maxScrollExtent));
      }
    });
  }

  @override
  Widget build(BuildContext context) {
    final state = ref.watch(readingControllerProvider(widget.articleId));
    if (state case ViewSuccess(:final data)) {
      final article = data.value;
      _label =
          'Article ${article.number}${article.title == null ? '' : ' — ${article.title}'}';
      unawaited(_restore());
    }
    return Scaffold(
      appBar: AppBar(
        leading: const ReadingBackButton(),
        title: Text(switch (state) {
          ViewSuccess(:final data) => 'Article ${data.value.number}',
          _ => 'Article',
        }),
        actions: [
          IconButton(
            tooltip: 'Smaller text',
            icon: const Icon(Icons.text_decrease),
            onPressed: () =>
                unawaited(ref.read(readerTextScaleProvider.notifier).step(-1)),
          ),
          IconButton(
            tooltip: 'Larger text',
            icon: const Icon(Icons.text_increase),
            onPressed: () =>
                unawaited(ref.read(readerTextScaleProvider.notifier).step(1)),
          ),
          if (state case ViewSuccess(:final data))
            BookmarkButton(
              target: Crumb(
                kind: ItemKind.article,
                id: data.value.id,
                key: 'article:${data.value.number}',
                ident: data.value.number,
                number: data.value.number,
                title: data.value.title,
              ),
            ),
        ],
      ),
      body: SafeArea(
        child: switch (state) {
          ViewInitial() || ViewEmpty() => const SizedBox.shrink(),
          ViewLoading() => const Center(child: CircularProgressIndicator()),
          ViewSuccess(:final data) =>
            NotificationListener<ScrollEndNotification>(
              onNotification: (_) {
                _savePosition();
                return false;
              },
              child: _ReaderBody(loaded: data, controller: _scroll),
            ),
          ViewError(:final message, :final retryable) => AppErrorState(
            message: message,
            onRetry: retryable
                ? () => ref
                      .read(
                        readingControllerProvider(widget.articleId).notifier,
                      )
                      .load()
                : null,
          ),
        },
      ),
    );
  }
}

class _ReaderBody extends ConsumerWidget {
  const _ReaderBody({required this.loaded, required this.controller});

  final Loaded<ArticleReading> loaded;
  final ScrollController controller;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final article = loaded.value;
    final colors = AppColors.of(context);
    final theme = Theme.of(context).textTheme;
    final scale = ref.watch(readerTextScaleProvider);
    final text = article.officialText;
    return ListView(
      controller: controller,
      padding: const EdgeInsets.all(AppSpacing.md),
      children: [
        EditionBanner(loaded: loaded),
        LocationTrail(location: article.location),
        Text(
          'Article ${article.number}',
          style: theme.labelLarge?.copyWith(color: colors.primary),
        ),
        Semantics(
          header: true,
          child: Text(article.title ?? '', style: theme.headlineSmall),
        ),
        if (article.omitted) ...[
          const SizedBox(height: AppSpacing.xs),
          Text(
            'This Article is printed as omitted in this edition.',
            style: theme.bodyMedium?.copyWith(color: colors.onSurfaceVariant),
          ),
        ],
        const SizedBox(height: AppSpacing.md),
        const _SectionLabel('Official text'),
        if (text != null && text.isNotEmpty)
          OfficialTextBlock(
            text: text,
            layout: article.layout,
            indents: article.indents,
            structure: article.structure,
            scale: scale,
          )
        else
          Text(
            article.notes?.omissionEvidence == null
                ? 'The edition prints no text for this Article.'
                : 'The edition prints no text for this Article. Its omission is '
                      'recorded in the source: ${article.notes!.omissionEvidence}',
            style: theme.bodyLarge,
          ),
        const SizedBox(height: AppSpacing.lg),
        _SourceSection(article: article),
        const SizedBox(height: AppSpacing.lg),
        _ExplanationSection(article: article),
        const SizedBox(height: AppSpacing.lg),
        AiSummarySection(
          articleId: article.id,
          hasExplanation: article.hasExplanation,
        ),
        if (article.related.isNotEmpty) ...[
          const SizedBox(height: AppSpacing.lg),
          const AppSectionHeader(
            title: 'Mentioned in this Article',
            subtitle: 'Provisions the official text refers to',
          ),
          for (final crumb in article.related) CrumbTile(crumb: crumb),
        ],
        const SizedBox(height: AppSpacing.lg),
        if (!article.omitted)
          ProgressPanel(
            item: ContentKey(ProgressContent.article, article.id),
            noun: 'Article',
          ),
        const SizedBox(height: AppSpacing.lg),
        NeighbourBar(previous: article.previous, next: article.next),
        const SizedBox(height: AppSpacing.xl),
      ],
    );
  }
}

class _SectionLabel extends StatelessWidget {
  const _SectionLabel(this.text);

  final String text;

  @override
  Widget build(BuildContext context) => Padding(
    padding: const EdgeInsets.only(bottom: AppSpacing.xs),
    child: Semantics(
      header: true,
      child: Text(
        text.toUpperCase(),
        style: Theme.of(context).textTheme.labelSmall?.copyWith(
          letterSpacing: 1.2,
          color: AppColors.of(context).primary,
        ),
      ),
    ),
  );
}

class _SourceSection extends StatelessWidget {
  const _SourceSection({required this.article});

  final ArticleReading article;

  @override
  Widget build(BuildContext context) {
    final colors = AppColors.of(context);
    final style = Theme.of(
      context,
    ).textTheme.bodySmall?.copyWith(color: colors.onSurfaceVariant);
    final pages = article.sourcePages;
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        const _SectionLabel('Source'),
        Text(
          '${article.sourceDocument} (version ${article.sourceVersion})',
          style: style,
        ),
        if (pages != null) Text(pages.label, style: style),
        if (article.titlesDiffer) ...[
          Text('Title in the contents: ${article.contentsTitle}', style: style),
          Text('Title in the text: ${article.bodyTitle}', style: style),
        ],
        for (final note in article.notes?.unanchoredNotes ?? const <String>[])
          Text.rich(
            TextSpan(
              children: [
                const TextSpan(text: 'Note printed in the source: '),
                ...inlineSpans(note),
              ],
            ),
            style: style,
          ),
        VisualCheckNotice(reasons: article.notes?.visualCheck ?? const []),
        SourceGapNotice(gaps: article.notes?.sourceGaps ?? const []),
      ],
    );
  }
}

/// Says the text is still being compared with the printed page, and why.
class VisualCheckNotice extends StatelessWidget {
  const VisualCheckNotice({required this.reasons, super.key});

  final List<String> reasons;

  @override
  Widget build(BuildContext context) {
    if (reasons.isEmpty) return const SizedBox.shrink();
    return Padding(
      padding: const EdgeInsets.only(top: AppSpacing.xs),
      child: Text(
        'Being compared with the printed page: ${reasons.join('; ')}.',
        style: Theme.of(
          context,
        ).textTheme.bodySmall?.copyWith(fontStyle: FontStyle.italic),
      ),
    );
  }
}

class _ExplanationSection extends ConsumerWidget {
  const _ExplanationSection({required this.article});

  final ArticleReading article;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final theme = Theme.of(context).textTheme;
    final colors = AppColors.of(context);
    if (!article.hasExplanation) {
      return Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          const _SectionLabel('Explanation'),
          Text(
            // None is ever written for an omitted Article, so none is pending.
            article.omitted
                ? 'This Article is printed as omitted, so no explanation is '
                      'written for it.'
                : 'An explanation of this Article has not been reviewed yet. '
                      'The official text above is complete.',
            style: theme.bodyMedium?.copyWith(color: colors.onSurfaceVariant),
          ),
        ],
      );
    }
    final explanation = ref.watch(explanationProvider(article.id));
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        const _SectionLabel(
          'Explanation — reviewed learning content, not the official text',
        ),
        switch (explanation) {
          AsyncData(:final value) when value != null => ExplanationCard(
            value: value.value,
          ),
          AsyncData() => Text(
            'No explanation is available.',
            style: theme.bodyMedium,
          ),
          AsyncError() => Text(
            'The explanation could not be loaded. The official text above is complete.',
            style: theme.bodyMedium,
          ),
          _ => const LinearProgressIndicator(),
        },
      ],
    );
  }
}

class ExplanationCard extends StatelessWidget {
  const ExplanationCard({required this.value, super.key});

  final Explanation value;

  @override
  Widget build(BuildContext context) {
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
    return AppCard(
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          part('What to understand', Text(value.goal, style: theme.bodyMedium)),
          part(
            'In plain words',
            Text(value.explanation, style: theme.bodyMedium),
          ),
          if (value.who.isNotEmpty) part('Who it concerns', bullets(value.who)),
          if (value.conditions.isNotEmpty)
            part(
              'Conditions, limits and exceptions',
              bullets(value.conditions),
            ),
          if (value.example != null)
            part(
              'Hypothetical example (not a real case)',
              Text(
                value.example!,
                style: theme.bodyMedium?.copyWith(fontStyle: FontStyle.italic),
              ),
            ),
          for (final section in value.sections)
            part(
              section.heading,
              Text(section.explanation, style: theme.bodyMedium),
            ),
          if (value.connections.isNotEmpty)
            part(
              'Connections',
              bullets([
                for (final c in value.connections)
                  '${_reference(c.ref)}: ${c.why}',
              ]),
            ),
          part('Recap', Text(value.recap, style: theme.bodyMedium)),
        ],
      ),
    );
  }

  static String _reference(String key) {
    final [kind, ident] = key.split(':');
    return switch (kind) {
      'article' => 'Article $ident',
      'schedule' => '${ident[0].toUpperCase()}${ident.substring(1)} Schedule',
      'preamble' => 'Preamble',
      _ => ident,
    };
  }
}

/// Adds or removes a bookmark; offline, says the change did not happen.
class BookmarkButton extends ConsumerWidget {
  const BookmarkButton({required this.target, super.key});

  final Crumb target;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    ref.watch(bookmarksControllerProvider);
    final on = ref
        .read(bookmarksControllerProvider.notifier)
        .isBookmarked(target.key);
    return IconButton(
      tooltip: on ? 'Remove bookmark' : 'Bookmark',
      icon: Icon(on ? Icons.bookmark : Icons.bookmark_border),
      onPressed: () async {
        try {
          await ref.read(bookmarksControllerProvider.notifier).toggle(target);
        } on AppError catch (error) {
          if (context.mounted) {
            AppSnackbar.show(
              context,
              message: error.messageKeepingContent,
              tone: AppSnackbarTone.error,
            );
          }
        } on ConstitutionRequestCancelled {
          // the screen went away
        }
      },
    );
  }
}
