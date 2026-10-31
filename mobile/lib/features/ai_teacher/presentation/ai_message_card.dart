/// One AI Teacher message — REQ-CIT-004, REQ-PLAY-018/020, section 16.3 (spec v3.5).
///
/// An answer always shows its sources: Articles from the Constitution as citation chips,
/// and the learner's own documents separately, labelled as not verified law; a document
/// deleted or expired since is shown as no longer available. The AI notice
/// and a report control are on every reply. A refusal shows the server's suggestions.
library;

import 'package:flutter/material.dart';

import '../../../core/theme/app_colors.dart';
import '../../../core/theme/app_spacing.dart';
import '../../../core/theme/app_typography.dart';
import '../../../shared/components/app_card.dart';
import '../../../shared/components/app_chip.dart';
import '../domain/ai_teacher.dart';
import '../../constitution/presentation/learn_citations.dart';

const documentSourceLabel = 'Your document — not verified law';

class AiMessageCard extends StatelessWidget {
  const AiMessageCard({
    required this.message,
    required this.onFollowUp,
    required this.onReport,
    super.key,
  });

  final AiMessage message;
  final void Function(String question) onFollowUp;
  final VoidCallback onReport;

  @override
  Widget build(BuildContext context) {
    final colors = AppColors.of(context);
    if (message.fromLearner) {
      return Align(
        alignment: Alignment.centerRight,
        child: ConstrainedBox(
          constraints: const BoxConstraints(maxWidth: 320),
          child: DecoratedBox(
            decoration: BoxDecoration(
              color: colors.primaryContainer,
              borderRadius: BorderRadius.circular(AppRadius.lg),
            ),
            child: Padding(
              padding: const EdgeInsets.all(AppSpacing.sm),
              child: Text(
                message.content,
                style: AppTypography.bodyMedium.copyWith(
                  color: message.pending
                      ? colors.onSurfaceVariant
                      : colors.onPrimaryContainer,
                ),
              ),
            ),
          ),
        ),
      );
    }
    final answer = message.answer;
    return AppCard(
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Text(
            answer?.text ?? message.content,
            style: AppTypography.bodyMedium.copyWith(color: colors.onSurface),
          ),
          if (answer != null && answer.citations.isNotEmpty) ...[
            const SizedBox(height: AppSpacing.sm),
            LearnCitationList(citations: answer.citations),
          ],
          if (answer != null && answer.documentCitations.isNotEmpty) ...[
            const SizedBox(height: AppSpacing.sm),
            Text(
              documentSourceLabel,
              style: AppTypography.labelMedium.copyWith(color: colors.warning),
            ),
            const SizedBox(height: AppSpacing.xxs),
            Wrap(
              spacing: AppSpacing.xs,
              runSpacing: AppSpacing.xs,
              children: [
                for (final c in answer.documentCitations)
                  message.unavailableDocumentIds.contains(c.documentId)
                      ? AppChip(
                          label: '${c.filename} · no longer available',
                          icon: Icons.block_outlined,
                        )
                      : AppChip(
                          label: '${c.filename} · ${c.pages}',
                          icon: Icons.description_outlined,
                          tone: AppChipTone.warning,
                        ),
              ],
            ),
            if (message.unavailableNote != null) ...[
              const SizedBox(height: AppSpacing.xxs),
              Text(
                message.unavailableNote!,
                style: AppTypography.bodySmall.copyWith(
                  color: colors.onSurfaceVariant,
                ),
              ),
            ],
          ],
          if (answer != null && answer.followUps.isNotEmpty) ...[
            const SizedBox(height: AppSpacing.sm),
            Wrap(
              spacing: AppSpacing.xs,
              runSpacing: AppSpacing.xs,
              children: [
                for (final q in answer.followUps)
                  AppChip(
                    label: q,
                    icon: Icons.question_answer_outlined,
                    tone: AppChipTone.neutral,
                    onTap: () => onFollowUp(q),
                  ),
              ],
            ),
          ],
          const SizedBox(height: AppSpacing.sm),
          Row(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Icon(Icons.auto_awesome_outlined, size: 16, color: colors.info),
              const SizedBox(width: AppSpacing.xs),
              Expanded(
                child: Text(
                  message.notice ?? '',
                  style: AppTypography.bodySmall.copyWith(
                    color: colors.onSurfaceVariant,
                  ),
                ),
              ),
              IconButton(
                tooltip: 'Report this answer',
                icon: const Icon(Icons.flag_outlined, size: 20),
                onPressed: onReport,
              ),
            ],
          ),
        ],
      ),
    );
  }
}
