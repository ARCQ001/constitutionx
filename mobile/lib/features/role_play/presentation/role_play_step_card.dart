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
import '../domain/role_play.dart';
import '../../constitution/presentation/learn_citations.dart';

class RolePlayStepCard extends StatelessWidget {
  const RolePlayStepCard({required this.step, required this.number, super.key});

  final RolePlayStep step;
  final int number;

  static AppChipTone toneOf(OutcomeStatus? status) => switch (status) {
    OutcomeStatus.permitted => AppChipTone.success,
    OutcomeStatus.prohibited => AppChipTone.danger,
    OutcomeStatus.conditional => AppChipTone.warning,
    null => AppChipTone.neutral,
  };

  static String delta(int value) => value > 0 ? '+$value' : '$value';

  @override
  Widget build(BuildContext context) {
    final colors = AppColors.of(context);
    final status = step.status;
    final scoreDelta = step.scoreDelta;
    return AppCard(
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Text(
            'Decision $number',
            style: AppTypography.labelMedium.copyWith(
              color: colors.onSurfaceVariant,
            ),
          ),
          const SizedBox(height: AppSpacing.xxs),
          Text(
            step.isWritten
                ? 'Your written decision'
                : step.optionTitle ?? 'Your choice',
            style: AppTypography.titleMedium.copyWith(color: colors.onSurface),
          ),
          const SizedBox(height: AppSpacing.xs),
          Wrap(
            spacing: AppSpacing.xs,
            runSpacing: AppSpacing.xs,
            children: [
              if (status != null)
                AppChip(label: status.label, tone: toneOf(status)),
              if (step.assessment case final a?)
                AppChip(label: a.label, tone: AppChipTone.info),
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
              Text('• $line', style: AppTypography.bodySmall),
          ],
          if (step.consequence case final consequence?
              when !step.isWritten) ...[
            const SizedBox(height: AppSpacing.xs),
            Text(
              'What follows: $consequence',
              style: AppTypography.bodyMedium.copyWith(
                color: colors.onSurfaceVariant,
              ),
            ),
          ],
          const SizedBox(height: AppSpacing.sm),
          LearnCitationList(citations: step.citations),
        ],
      ),
    );
  }
}
