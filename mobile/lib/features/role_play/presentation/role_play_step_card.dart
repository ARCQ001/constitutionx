/// One decision's outcome — REQ-RP-006, REQ-RP-007, REQ-CIT-004.
///
/// Shows what was chosen, the server's status, explanation, consequence, the
/// score change and the sources. A prohibited choice is shown as a step with
/// its consequence, not as an error (REQ-RP-007). An outcome without sources
/// is never shown: the wire layer refuses one.
library;

import 'package:flutter/material.dart';

import '../../../core/theme/app_colors.dart';
import '../../../core/theme/app_spacing.dart';
import '../../../core/theme/app_typography.dart';
import '../../../shared/components/app_card.dart';
import '../../../shared/components/app_chip.dart';
import '../../../shared/components/app_status_badge.dart';
import '../domain/role_play.dart';
import '../domain/role_play_assessment.dart';
import '../../constitution/presentation/learn_citations.dart';

/// The badge kind for a server outcome status. The word is the domain's label.
AppStatusKind statusKindOf(OutcomeStatus status) => switch (status) {
  OutcomeStatus.permitted => AppStatusKind.permitted,
  OutcomeStatus.prohibited => AppStatusKind.prohibited,
  OutcomeStatus.conditional => AppStatusKind.conditional,
};

/// The badge kind for a written decision's overall verdict.
AppStatusKind verdictKindOf(DecisionVerdict verdict) => switch (verdict) {
  DecisionVerdict.allowed => AppStatusKind.permitted,
  DecisionVerdict.notAllowed => AppStatusKind.prohibited,
  DecisionVerdict.conditionsRequired => AppStatusKind.conditional,
  DecisionVerdict.cannotDetermine => AppStatusKind.unknown,
};

/// The badge kind for one clause's result.
AppStatusKind clauseKindOf(ClauseResult result) => switch (result) {
  ClauseResult.allowed => AppStatusKind.permitted,
  ClauseResult.notAllowed => AppStatusKind.prohibited,
  ClauseResult.conditionsRequired => AppStatusKind.conditional,
  ClauseResult.unresolved => AppStatusKind.unknown,
};

class RolePlayStepCard extends StatelessWidget {
  const RolePlayStepCard({required this.step, required this.number, super.key});

  final RolePlayStep step;
  final int number;

  static String delta(int value) => value > 0 ? '+$value' : '$value';

  @override
  Widget build(BuildContext context) {
    final colors = AppColors.of(context);
    final status = step.status;
    final scoreDelta = step.scoreDelta;
    return AppCard(
      padding: const EdgeInsets.all(AppSpacing.md + AppSpacing.xxs),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Semantics(
            label: 'Decision $number',
            excludeSemantics: true,
            child: Text(
              'DECISION $number',
              style: AppTypography.overline.copyWith(
                color: colors.onSurfaceVariant,
              ),
            ),
          ),
          const SizedBox(height: AppSpacing.xxs),
          Text(
            step.isWritten
                ? 'Your written decision'
                : step.optionTitle ?? 'Your choice',
            style: AppTypography.titleMedium.copyWith(color: colors.onSurface),
          ),
          const SizedBox(height: AppSpacing.sm),
          Wrap(
            spacing: AppSpacing.xs,
            runSpacing: AppSpacing.xs,
            crossAxisAlignment: WrapCrossAlignment.center,
            children: [
              if (status != null)
                AppStatusBadge(label: status.label, kind: statusKindOf(status)),
              if (step.assessment case final a?)
                AppStatusBadge(label: a.label, kind: verdictKindOf(a.verdict)),
              if (scoreDelta != null)
                AppChip(
                  label: 'Score ${delta(scoreDelta)}',
                  tone: AppChipTone.neutral,
                ),
            ],
          ),
          if (step.explanation case final explanation?) ...[
            const SizedBox(height: AppSpacing.sm),
            Text(
              explanation,
              style: AppTypography.bodyMedium.copyWith(color: colors.onSurface),
            ),
          ],
          if (step.assessment case final a? when a.learned.isNotEmpty) ...[
            const SizedBox(height: AppSpacing.xs),
            for (final line in a.learned)
              Text(
                '• $line',
                style: AppTypography.bodySmall.copyWith(
                  color: colors.onSurface,
                ),
              ),
          ],
          if (step.consequence case final consequence?
              when !step.isWritten) ...[
            const SizedBox(height: AppSpacing.sm),
            _Consequence(text: 'What follows: $consequence'),
          ],
          const SizedBox(height: AppSpacing.sm),
          const Divider(height: AppSpacing.md),
          LearnCitationList(citations: step.citations),
        ],
      ),
    );
  }
}

/// The consequence of a choice, set apart on a quiet panel with a saffron edge.
class _Consequence extends StatelessWidget {
  const _Consequence({required this.text});

  final String text;

  @override
  Widget build(BuildContext context) {
    final colors = AppColors.of(context);
    return ClipRRect(
      borderRadius: BorderRadius.circular(AppRadius.md),
      child: Container(
        width: double.infinity,
        padding: const EdgeInsets.all(AppSpacing.sm),
        decoration: BoxDecoration(
          color: colors.surfaceVariant,
          border: Border(left: BorderSide(color: colors.secondary, width: 3)),
        ),
        child: Text(
          text,
          style: AppTypography.bodyMedium.copyWith(
            color: colors.onSurfaceVariant,
          ),
        ),
      ),
    );
  }
}
