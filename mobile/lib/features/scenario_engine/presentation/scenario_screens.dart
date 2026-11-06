/// Scenario Engine screens — section 18 (REQ-SCN-002–009).
///
/// The list shows reviewed scenarios only (the server decides). The analysis screen asks
/// for a situation, then shows: an emergency message first when there is one (REQ-SCN-009);
/// otherwise the facts with their states, each option with the Rule Engine's status and its
/// sources, clarifying questions for missing facts (REQ-SCN-006), and the disclaimer, never
/// collapsed (REQ-SCN-008).
library;

import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';

import '../../../core/errors/app_error.dart';
import '../../../core/network/api_client.dart';
import '../../../core/routing/app_router.dart';
import '../../../core/theme/app_colors.dart';
import '../../../core/theme/app_spacing.dart';
import '../../../core/theme/app_typography.dart';
import '../../../shared/components/app_card.dart';
import '../../../shared/components/app_chip.dart';
import '../../../shared/components/app_status_badge.dart';
import '../../../shared/components/app_empty_state.dart';
import '../../../shared/components/app_error_state.dart';
import '../../../shared/components/app_library_filter.dart';
import '../../../shared/components/app_list_tile.dart';
import '../data/scenario_api.dart';
import '../../constitution/presentation/learn_citations.dart';

final scenarioApiProvider = Provider<ScenarioApi>(
  (ref) => ScenarioApi(ref.watch(apiClientProvider)),
);

final scenarioListProvider = FutureProvider.autoDispose<List<ScenarioSummary>>(
  (ref) => ref.watch(scenarioApiProvider).list(),
);

class ScenarioListScreen extends ConsumerWidget {
  const ScenarioListScreen({super.key});

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final state = ref.watch(scenarioListProvider);
    return Scaffold(
      appBar: AppBar(title: const Text('Real-life scenarios')),
      body: SafeArea(
        child: state.when(
          loading: () => const Center(child: CircularProgressIndicator()),
          error: (error, _) => AppErrorState(
            message: error is AppError
                ? error.message
                : AppErrorCode.internal.message,
            onRetry: () => ref.invalidate(scenarioListProvider),
          ),
          data: (items) => items.isEmpty
              ? AppEmptyState(
                  icon: Icons.gavel_outlined,
                  title: 'No scenarios yet',
                  message:
                      'Scenarios will appear here once their rules have been reviewed '
                      'against their sources.',
                  actionLabel: 'Check again',
                  onAction: () => ref.invalidate(scenarioListProvider),
                )
              : _ScenarioLibrary(items: items),
        ),
      ),
    );
  }
}

/// The served scenarios with search and a topic filter.
class _ScenarioLibrary extends StatefulWidget {
  const _ScenarioLibrary({required this.items});

  final List<ScenarioSummary> items;

  @override
  State<_ScenarioLibrary> createState() => _ScenarioLibraryState();
}

class _ScenarioLibraryState extends State<_ScenarioLibrary> {
  String _query = '';
  String? _topic;

  @override
  Widget build(BuildContext context) {
    final topics = {for (final s in widget.items) ?s.topic}.toList()..sort();
    final shown = [
      for (final s in widget.items)
        if ((_topic == null || s.topic == _topic) &&
            matchesQuery(_query, [s.title, s.description, s.topic]))
          s,
    ];
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        AppLibraryFilter(
          facets: topics,
          selected: _topic,
          onFacet: (topic) => setState(() => _topic = topic),
          onQuery: (query) => setState(() => _query = query),
          hint: 'Search situations or topics',
          shown: shown.length,
          total: widget.items.length,
        ),
        Expanded(
          child: shown.isEmpty
              ? const AppEmptyState(
                  icon: Icons.search_off,
                  title: 'No matching scenarios',
                  message: 'Try another word or choose All topics.',
                )
              : ListView.builder(
                  padding: const EdgeInsets.fromLTRB(
                    AppSpacing.md,
                    0,
                    AppSpacing.md,
                    AppSpacing.md,
                  ),
                  itemCount: shown.length,
                  itemBuilder: (context, index) {
                    final s = shown[index];
                    final label = [?s.topic, ?s.difficulty].join(' · ');
                    return Padding(
                      key: ValueKey<String>(s.id),
                      padding: const EdgeInsets.only(bottom: AppSpacing.xs),
                      child: AppCard(
                        padding: EdgeInsets.zero,
                        child: AppListTile(
                          leading: CircleAvatar(
                            backgroundColor: facetTint(
                              context,
                              s.topic ?? s.title,
                            ),
                            foregroundColor: Theme.of(
                              context,
                            ).colorScheme.onSurface,
                            child: const Icon(Icons.gavel_outlined, size: 20),
                          ),
                          title: s.title,
                          subtitleMaxLines: 3,
                          subtitle: [
                            if (label.isNotEmpty) label,
                            ?s.description,
                          ].join(' · '),
                          semanticLabel: [
                            s.title,
                            if (label.isNotEmpty) label,
                          ].join(', '),
                          onTap: () => context.push(AppRoutes.scenario(s.id)),
                        ),
                      ),
                    );
                  },
                ),
        ),
      ],
    );
  }
}

class ScenarioScreen extends ConsumerStatefulWidget {
  const ScenarioScreen({required this.scenarioId, super.key});

  final String scenarioId;

  @override
  ConsumerState<ScenarioScreen> createState() => _ScenarioScreenState();
}

class _ScenarioScreenState extends ConsumerState<ScenarioScreen> {
  final _input = TextEditingController();
  List<String> _questions = const [];
  ScenarioAnalysis? _result;
  String? _error;
  bool _busy = false;

  @override
  void initState() {
    super.initState();
    ref
        .read(scenarioApiProvider)
        .factQuestions(widget.scenarioId)
        .then(
          (q) => mounted ? setState(() => _questions = q) : null,
          onError: (_) {},
        );
  }

  @override
  void dispose() {
    _input.dispose();
    super.dispose();
  }

  Future<void> _analyze() async {
    final text = _input.text.trim();
    if (text.length < 10 || _busy) return;
    setState(() {
      _busy = true;
      _error = null;
    });
    try {
      final result = await ref
          .read(scenarioApiProvider)
          .analyze(widget.scenarioId, text);
      if (mounted) setState(() => _result = result);
    } on AppError catch (error) {
      if (mounted) setState(() => _error = error.message);
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final colors = AppColors.of(context);
    final result = _result;
    return Scaffold(
      appBar: AppBar(title: const Text('Your situation')),
      body: SafeArea(
        child: ListView(
          padding: const EdgeInsets.all(AppSpacing.md),
          children: [
            if (_questions.isNotEmpty) ...[
              Text(
                'It helps to say:',
                style: AppTypography.labelMedium.copyWith(
                  color: colors.onSurfaceVariant,
                ),
              ),
              for (final q in _questions)
                Text('• $q', style: AppTypography.bodySmall),
              const SizedBox(height: AppSpacing.sm),
            ],
            TextField(
              controller: _input,
              minLines: 3,
              maxLines: 8,
              maxLength: 2000,
              decoration: const InputDecoration(
                hintText: 'Describe what happened',
              ),
            ),
            FilledButton.icon(
              onPressed: _busy ? null : _analyze,
              icon: _busy
                  ? const SizedBox.square(
                      dimension: 16,
                      child: CircularProgressIndicator(strokeWidth: 2),
                    )
                  : const Icon(Icons.search),
              label: const Text('Explain the constitutional position'),
            ),
            if (_error case final error?) ...[
              const SizedBox(height: AppSpacing.sm),
              Text(error, style: TextStyle(color: colors.error)),
            ],
            if (result != null) ...[
              const SizedBox(height: AppSpacing.md),
              _ResultView(result: result),
            ],
          ],
        ),
      ),
    );
  }
}

class _ResultView extends StatelessWidget {
  const _ResultView({required this.result});

  final ScenarioAnalysis result;

  static AppStatusKind kind(String status) => switch (status) {
    'permitted' => AppStatusKind.permitted,
    'prohibited' => AppStatusKind.prohibited,
    'conditional' => AppStatusKind.conditional,
    _ => AppStatusKind.unknown,
  };

  /// What a status means, in words that cannot be read as permission: "conditional" is
  /// "not decided" until the listed facts are confirmed, and "unknown" is "not
  /// determined" by the reviewed rules, which do not cover every provision.
  static String statusLabel(String status) => switch (status) {
    'permitted' => 'Permitted by the cited clause',
    'prohibited' => 'Prohibited by the cited clause',
    'conditional' => 'Not decided: depends on the facts listed',
    _ => 'Not determined by these rules',
  };

  /// The precise label when the optional extension is present; [statusLabel] otherwise.
  static String optionLabel(ScenarioOption o) =>
      switch ((o.status, o.ruleStatus, o.undeterminedReason)) {
        ('conditional', 'prohibited', _) =>
          'May be prohibited, once the listed facts are confirmed',
        ('conditional', 'permitted', _) =>
          'May be permitted, once the listed facts are confirmed',
        ('conditional', 'conditional', _) => 'Conditions or approvals needed',
        ('unknown', _, 'missing_facts') =>
          'Not decided yet: more information needed',
        ('unknown', _, 'outside_rule_set') =>
          'Not determined: outside the rules checked',
        _ => statusLabel(o.status),
      };

  static const coverageNote =
      'These facts fall outside the reviewed rules for this scenario. Whether the '
      'action is lawful is not determined here; other provisions have not been '
      'evaluated.';

  /// Whether the person said it, or it was only assumed (and so not relied on).
  static String factLabel(String state) => switch (state) {
    'provided' => 'you said',
    'inferred' => 'assumed, not relied on',
    'ambiguous' => 'unclear',
    _ => 'not mentioned',
  };

  static const assessedNote =
      'Each card assesses a possible action against the reviewed rules for this '
      'scenario. It is not a finding that the action happened, and provisions outside '
      'these rules have not been evaluated.';

  @override
  Widget build(BuildContext context) {
    final colors = AppColors.of(context);
    if (result.emergency case final emergency?) {
      return AppCard(
        child: Row(
          children: [
            Icon(Icons.warning_amber_rounded, color: colors.error),
            const SizedBox(width: AppSpacing.xs),
            Expanded(
              child: Text(
                emergency,
                style: AppTypography.bodyLarge.copyWith(color: colors.error),
              ),
            ),
          ],
        ),
      );
    }
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        if (result.summary case final summary?)
          Text(summary, style: AppTypography.bodyMedium),
        const SizedBox(height: AppSpacing.sm),
        Wrap(
          spacing: AppSpacing.xs,
          runSpacing: AppSpacing.xs,
          children: [
            for (final f in result.facts)
              AppChip(
                label: '${f.key.replaceAll('_', ' ')}: ${factLabel(f.state)}',
                tone: AppChipTone.neutral,
              ),
          ],
        ),
        const SizedBox(height: AppSpacing.sm),
        if (result.options.isNotEmpty) ...[
          Text(
            assessedNote,
            style: AppTypography.bodySmall.copyWith(
              color: colors.onSurfaceVariant,
            ),
          ),
          const SizedBox(height: AppSpacing.xs),
        ],
        for (final o in result.options)
          Padding(
            padding: const EdgeInsets.only(bottom: AppSpacing.xs),
            child: AppCard(
              padding: const EdgeInsets.all(AppSpacing.md + AppSpacing.xxs),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Text(o.title, style: AppTypography.titleMedium),
                  const SizedBox(height: AppSpacing.xs),
                  AppStatusBadge(label: optionLabel(o), kind: kind(o.status)),
                  const SizedBox(height: AppSpacing.xs),
                  Text(o.description, style: AppTypography.bodyMedium),
                  if (o.undeterminedReason == 'outside_rule_set')
                    Text(
                      coverageNote,
                      style: AppTypography.bodySmall.copyWith(
                        color: colors.onSurfaceVariant,
                      ),
                    ),
                  for (final q in o.questions)
                    Text('• $q', style: AppTypography.bodySmall),
                  if (o.preconditions.isNotEmpty)
                    Text(
                      'Depends on: ${o.preconditions.map((p) => p.replaceAll('_', ' ')).join(', ')}',
                      style: AppTypography.bodySmall.copyWith(
                        color: colors.onSurfaceVariant,
                      ),
                    ),
                  const Divider(height: AppSpacing.lg),
                  LearnCitationList(citations: o.citations),
                ],
              ),
            ),
          ),
        for (final (article, why, citations) in result.provisions)
          Padding(
            padding: const EdgeInsets.only(bottom: AppSpacing.xs),
            child: AppCard(
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Text('Article $article', style: AppTypography.titleMedium),
                  const SizedBox(height: AppSpacing.xxs),
                  Text(why, style: AppTypography.bodyMedium),
                  const SizedBox(height: AppSpacing.xs),
                  LearnCitationList(citations: citations),
                ],
              ),
            ),
          ),
        if (result.questions.isNotEmpty) ...[
          const SizedBox(height: AppSpacing.sm),
          Text(
            'To be more certain, tell me:',
            style: AppTypography.labelMedium,
          ),
          for (final q in result.questions) Text('• $q'),
        ],
        const SizedBox(height: AppSpacing.sm),
        Text(
          result.disclaimer ?? '',
          style: AppTypography.bodySmall.copyWith(
            color: colors.onSurfaceVariant,
          ),
        ),
        if (result.notice case final notice?)
          Text(
            notice,
            style: AppTypography.bodySmall.copyWith(
              color: colors.onSurfaceVariant,
            ),
          ),
      ],
    );
  }
}
