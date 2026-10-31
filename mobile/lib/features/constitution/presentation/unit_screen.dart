/// One Part, Chapter, sub-heading, Schedule, Schedule part, Appendix or the
/// Preamble — ADR 0019.
///
/// Its place, its text where it has any (the Preamble, Schedules, Appendices),
/// what it contains in printed order, its neighbours, its PDF pages and the
/// edition. A Schedule printed as a table or form is shown line by line.
library;

import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../../core/theme/app_colors.dart';
import '../../../core/theme/app_spacing.dart';
import '../../../shared/components/app_error_state.dart';
import '../../../shared/components/app_section_header.dart';
import '../../../shared/models/view_state.dart';
import '../application/constitution_controllers.dart';
import '../data/constitution_repository.dart';
import '../domain/constitution.dart';
import 'constitution_text_view.dart';
import 'constitution_widgets.dart';
import 'reading_chrome.dart';
import 'structure_view.dart';
import 'reader_screen.dart';

class UnitScreen extends ConsumerStatefulWidget {
  const UnitScreen({required this.unitId, super.key});

  final String unitId;

  @override
  ConsumerState<UnitScreen> createState() => _UnitScreenState();
}

class _UnitScreenState extends ConsumerState<UnitScreen> {
  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (!mounted) return;
      unawaited(
        ref.read(unitControllerProvider(widget.unitId).notifier).load(),
      );
      if (ref.read(bookmarksControllerProvider) is ViewInitial) {
        unawaited(ref.read(bookmarksControllerProvider.notifier).load());
      }
    });
  }

  /// The router can reuse this screen for another unit (a `go` between two
  /// units' routes): the new unit is loaded, or the screen would stay blank.
  @override
  void didUpdateWidget(UnitScreen oldWidget) {
    super.didUpdateWidget(oldWidget);
    if (oldWidget.unitId == widget.unitId) return;
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (!mounted) return;
      unawaited(
        ref.read(unitControllerProvider(widget.unitId).notifier).load(),
      );
    });
  }

  @override
  Widget build(BuildContext context) {
    final state = ref.watch(unitControllerProvider(widget.unitId));
    final title = switch (state) {
      ViewSuccess(:final data) => data.value.crumb.reference,
      _ => '',
    };
    return Scaffold(
      appBar: AppBar(
        leading: const ReadingBackButton(),
        title: Text(title),
        actions: [
          // the same device-wide text size as the Article reader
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
            BookmarkButton(target: data.value.crumb),
        ],
      ),
      body: SafeArea(
        child: switch (state) {
          ViewInitial() || ViewEmpty() => const SizedBox.shrink(),
          ViewLoading() => const Center(child: CircularProgressIndicator()),
          ViewSuccess(:final data) => _UnitBody(loaded: data),
          ViewError(:final message, :final retryable) => AppErrorState(
            message: message,
            onRetry: retryable
                ? () => ref
                      .read(unitControllerProvider(widget.unitId).notifier)
                      .load()
                : null,
          ),
        },
      ),
    );
  }
}

class _UnitBody extends ConsumerWidget {
  const _UnitBody({required this.loaded});

  final Loaded<UnitDetail> loaded;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final unit = loaded.value;
    final colors = AppColors.of(context);
    final theme = Theme.of(context).textTheme;
    final scale = ref.watch(readerTextScaleProvider);
    final text = unit.officialText;
    // A unit lists its children without their status; the outline has it.
    final omitted = switch (ref.watch(outlineControllerProvider)) {
      ViewSuccess(:final data) => {
        for (final item in data.value.items)
          if (item.omitted) item.crumb.key,
      },
      _ => const <String>{},
    };
    return ListView(
      padding: const EdgeInsets.all(AppSpacing.md),
      children: [
        EditionBanner(loaded: loaded, edition: unit.edition),
        LocationTrail(location: unit.location),
        Semantics(
          header: true,
          child: Text(
            unit.crumb.title ?? unit.crumb.reference,
            style: theme.headlineSmall,
          ),
        ),
        if (unit.legalStatus == 'omitted') ...[
          const SizedBox(height: AppSpacing.xs),
          const Align(alignment: Alignment.centerLeft, child: OmittedChip()),
        ],
        const SizedBox(height: AppSpacing.md),
        if (text != null && text.isNotEmpty)
          OfficialTextBlock(
            text: text,
            layout: unit.layout,
            indents: unit.indents,
            structure: unit.structure,
            scale: scale,
          ),
        SourceGapNotice(gaps: unit.notes.sourceGaps),
        if (unit.hasExplanation) ...[
          const SizedBox(height: AppSpacing.lg),
          _UnitExplanation(unitId: unit.crumb.id ?? ''),
        ],
        for (final note in [
          ...unit.notes.unanchoredNotes,
          ...unit.notes.omittedHeadings,
        ])
          Padding(
            padding: const EdgeInsets.only(top: AppSpacing.xs),
            child: Text.rich(
              TextSpan(
                children: [
                  const TextSpan(text: 'Note printed in the source: '),
                  ...inlineSpans(note),
                ],
              ),
              style: theme.bodySmall?.copyWith(color: colors.onSurfaceVariant),
            ),
          ),
        if (unit.children.isNotEmpty) ...[
          const SizedBox(height: AppSpacing.lg),
          const AppSectionHeader(title: 'Contents'),
          for (final child in unit.children)
            CrumbTile(crumb: child, omitted: omitted.contains(child.key)),
        ],
        const SizedBox(height: AppSpacing.lg),
        VisualCheckNotice(reasons: unit.notes.visualCheck),
        Text(
          'Source: ${unit.edition.document}, ${unit.sourcePages.label}.',
          style: theme.bodySmall?.copyWith(color: colors.onSurfaceVariant),
        ),
        const SizedBox(height: AppSpacing.md),
        NeighbourBar(previous: unit.previous, next: unit.next),
      ],
    );
  }
}

class _UnitExplanation extends ConsumerWidget {
  const _UnitExplanation({required this.unitId});

  final String unitId;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final theme = Theme.of(context).textTheme;
    final explanation = ref.watch(unitExplanationProvider(unitId));
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        Semantics(
          header: true,
          child: Text(
            'EXPLANATION — REVIEWED LEARNING CONTENT, NOT THE OFFICIAL TEXT',
            style: theme.labelSmall?.copyWith(letterSpacing: 1.2),
          ),
        ),
        const SizedBox(height: AppSpacing.xs),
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
