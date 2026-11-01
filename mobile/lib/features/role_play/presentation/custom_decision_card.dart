/// "Write your own decision" — section 19 with the Scenario Engine (proposed).
///
/// Shown only when the session offers it. The result shows, per action the
/// decision touches, the server's verdict in its own words, why (the reviewed
/// rule's paraphrase, apart from any AI-assisted wording), the conditions or
/// approvals required, a compliant alternative where the reviewed rule names
/// one, the questions that would decide it, the sources, and what the decision
/// shows about the role. Nothing is computed here.
library;

import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../../core/theme/app_colors.dart';
import '../../../core/theme/app_spacing.dart';
import '../../../core/theme/app_typography.dart';
import '../../../shared/components/app_button.dart';
import '../../../shared/components/app_card.dart';
import '../../../shared/components/app_status_badge.dart';
import '../../../shared/components/app_text_field.dart';
import '../application/custom_decision_controller.dart';
import '../domain/role_play_assessment.dart';
import '../../constitution/presentation/learn_citations.dart';
import 'role_play_step_card.dart';

class CustomDecisionCard extends ConsumerStatefulWidget {
  const CustomDecisionCard({
    required this.sessionId,
    required this.scenarioId,
    super.key,
  });

  final String sessionId;
  final String scenarioId;

  @override
  ConsumerState<CustomDecisionCard> createState() => _CustomDecisionState();
}

class _CustomDecisionState extends ConsumerState<CustomDecisionCard> {
  late final CustomDecisionController _decision = ref.read(
    customDecisionProvider((widget.sessionId, widget.scenarioId)).notifier,
  );
  late final TextEditingController _text = TextEditingController(
    text: _decision.draft,
  )..addListener(() => _decision.updateDraft(_text.text));

  @override
  void dispose() {
    _text.dispose();
    super.dispose();
  }

  void _submit() => ref
      .read(
        customDecisionProvider((widget.sessionId, widget.scenarioId)).notifier,
      )
      .submit(_text.text);

  @override
  Widget build(BuildContext context) {
    final state = ref.watch(
      customDecisionProvider((widget.sessionId, widget.scenarioId)),
    );
    return AppCard(
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          Text('Write your own decision', style: AppTypography.titleMedium),
          const SizedBox(height: AppSpacing.xxs),
          Text(
            'Describe what you would do. It is assessed only against the '
            'reviewed rules for this situation; missing facts are asked, never '
            'assumed.',
            style: AppTypography.bodySmall,
          ),
          const SizedBox(height: AppSpacing.xs),
          AppTextField(
            label: 'Your decision',
            controller: _text,
            maxLength: 1000,
          ),
          const SizedBox(height: AppSpacing.xs),
          AppButton(
            label: state is CustomDecisionFailed && state.error.isRetryable
                ? 'Try again'
                : 'Assess my decision',
            icon: Icons.gavel_outlined,
            onPressed: state is CustomDecisionSending ? null : _submit,
          ),
          if (state case CustomDecisionFailed(:final error)) ...[
            const SizedBox(height: AppSpacing.xs),
            Text(
              error.message,
              style: AppTypography.bodyMedium.copyWith(
                color: AppColors.of(context).error,
              ),
            ),
          ],
          if (state case CustomDecisionEmergency(:final message)) ...[
            const SizedBox(height: AppSpacing.xs),
            Text(
              message,
              style: AppTypography.bodyLarge.copyWith(
                color: AppColors.of(context).error,
              ),
            ),
          ],
          if (state case CustomDecisionAssessed(:final assessment)) ...[
            const SizedBox(height: AppSpacing.sm),
            AssessmentView(assessment: assessment),
          ],
        ],
      ),
    );
  }
}

/// The whole assessment: the overall verdict, every clause, what was used and
/// what was not, what it shows about the role, and the explicit next step.
class AssessmentView extends StatelessWidget {
  const AssessmentView({required this.assessment, super.key});

  final DecisionAssessment assessment;

  @override
  Widget build(BuildContext context) {
    final a = assessment;
    final muted = AppTypography.bodySmall.copyWith(
      color: AppColors.of(context).onSurfaceVariant,
    );
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        AppStatusBadge(label: a.label, kind: verdictKindOf(a.verdict)),
        const SizedBox(height: AppSpacing.xs),
        Text(a.summary, style: AppTypography.bodyMedium),
        if (a.situationFacts.isNotEmpty)
          _List(
            title: 'Facts set by this situation (used as given)',
            items: a.situationFacts,
          ),
        if (a.conflicts.isNotEmpty)
          _List(
            title: 'Your text differed from the situation',
            items: a.conflicts,
          ),
        for (final c in a.clauses) _ClauseView(clause: c),
        if (a.outsideCoverage.isNotEmpty)
          _List(title: 'Outside the reviewed rules', items: a.outsideCoverage),
        if (a.assumptionsNotUsed.isNotEmpty)
          _List(title: 'Assumed, so not used', items: a.assumptionsNotUsed),
        if (a.questions.isNotEmpty)
          _List(title: 'To decide, tell me', items: a.questions),
        if (a.modelExplanation case final plain?) ...[
          const SizedBox(height: AppSpacing.xs),
          Text(
            'In plain words (AI-assisted): $plain',
            style: AppTypography.bodySmall,
          ),
        ],
        if (a.learned.isNotEmpty)
          _List(title: 'What this shows about the role', items: a.learned),
        const SizedBox(height: AppSpacing.xs),
        Text(
          a.scoreDelta == 0
              ? 'No points: nothing was scored for missing facts or coverage.'
              : 'Educational points: ${a.scoreDelta > 0 ? '+' : ''}${a.scoreDelta}',
          style: muted,
        ),
        const SizedBox(height: AppSpacing.xs),
        Semantics(
          label: 'Next step',
          child: Text(a.nextActionText, style: AppTypography.labelLarge),
        ),
        const SizedBox(height: AppSpacing.xxs),
        Text(a.notice, style: muted),
      ],
    );
  }
}

class _List extends StatelessWidget {
  const _List({required this.title, required this.items});

  final String title;
  final List<String> items;

  @override
  Widget build(BuildContext context) {
    return Padding(
      padding: const EdgeInsets.only(top: AppSpacing.xs),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Text('$title:', style: AppTypography.labelMedium),
          for (final i in items) Text('• $i', style: AppTypography.bodyMedium),
        ],
      ),
    );
  }
}

class _ClauseView extends StatelessWidget {
  const _ClauseView({required this.clause});

  final ClauseAssessment clause;

  @override
  Widget build(BuildContext context) {
    final c = clause;
    final colors = AppColors.of(context);
    return Container(
      width: double.infinity,
      margin: const EdgeInsets.only(top: AppSpacing.sm),
      padding: const EdgeInsets.all(AppSpacing.sm),
      decoration: BoxDecoration(
        color: colors.surfaceVariant,
        borderRadius: BorderRadius.circular(AppRadius.md),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Text('${c.clause} · ${c.action}', style: AppTypography.labelLarge),
          const SizedBox(height: AppSpacing.xxs),
          AppStatusBadge(label: c.result.label, kind: clauseKindOf(c.result)),
          const SizedBox(height: AppSpacing.xxs),
          Text('Why: ${c.why}', style: AppTypography.bodyMedium),
          if (c.conditions.isNotEmpty)
            _List(
              title: 'Conditions or approvals required',
              items: c.conditions,
            ),
          if (c.compliantAlternative case final alternative?)
            Text(
              'A compliant alternative: $alternative',
              style: AppTypography.bodyMedium,
            ),
          if (c.questions.isNotEmpty)
            _List(title: 'Missing facts', items: c.questions),
          if (c.citations.isNotEmpty) LearnCitationList(citations: c.citations),
        ],
      ),
    );
  }
}
