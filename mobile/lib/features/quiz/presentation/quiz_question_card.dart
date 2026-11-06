/// One question and its choices — section 22 (REQ-QZ-001); REQ-A11Y-003,
/// REQ-A11Y-004, REQ-A11Y-008.
///
/// Option questions accept every option that applies (the server grades the
/// exact set, and how many are correct is never revealed before submission);
/// a true/false question is one choice of two. Each choice is a full-width
/// target at least 48 dp tall that a screen reader announces as a checkbox or a
/// radio button with its state. Long prompts and options wrap; nothing is cut.
library;

import 'package:flutter/material.dart';

import '../../../core/theme/app_colors.dart';
import '../../../core/theme/app_spacing.dart';
import '../../../shared/components/app_card.dart';
import '../domain/quiz.dart';

class QuizQuestionCard extends StatelessWidget {
  const QuizQuestionCard({
    required this.number,
    required this.total,
    required this.question,
    required this.choice,
    required this.enabled,
    required this.onChoose,
    super.key,
  });

  final int number;
  final int total;
  final QuizQuestion question;
  final Choice? choice;
  final bool enabled;
  final ValueChanged<Choice> onChoose;

  @override
  Widget build(BuildContext context) {
    final textTheme = Theme.of(context).textTheme;
    final colors = AppColors.of(context);
    return AppCard(
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          Text(
            'Question $number of $total',
            style: textTheme.labelLarge?.copyWith(color: colors.primary),
          ),
          const SizedBox(height: AppSpacing.xxs),
          Semantics(
            header: true,
            child: Text(question.prompt, style: textTheme.titleMedium),
          ),
          const SizedBox(height: AppSpacing.xs),
          if (question.type.usesOptions) ...[
            Text(
              'Select every answer that applies.',
              style: textTheme.bodySmall?.copyWith(
                color: colors.onSurfaceVariant,
              ),
            ),
            const SizedBox(height: AppSpacing.xs),
            for (final option in question.options)
              ChoiceTile(
                label: option.text,
                selected: switch (choice) {
                  OptionsChoice(:final optionIds) => optionIds.contains(
                    option.id,
                  ),
                  _ => false,
                },
                exclusive: false,
                enabled: enabled,
                onTap: () => onChoose(_toggled(option.id)),
              ),
          ] else
            for (final value in const [true, false])
              ChoiceTile(
                label: value ? 'True' : 'False',
                selected: choice == BooleanChoice(value),
                exclusive: true,
                enabled: enabled,
                onTap: () => onChoose(BooleanChoice(value)),
              ),
        ],
      ),
    );
  }

  Choice _toggled(String optionId) {
    final current = switch (choice) {
      OptionsChoice(:final optionIds) => {...optionIds},
      _ => <String>{},
    };
    if (!current.remove(optionId)) current.add(optionId);
    return OptionsChoice(current);
  }
}

/// A selectable answer: a checkbox, or a radio button when [exclusive].
@visibleForTesting
class ChoiceTile extends StatelessWidget {
  const ChoiceTile({
    required this.label,
    required this.selected,
    required this.exclusive,
    required this.enabled,
    required this.onTap,
    super.key,
  });

  final String label;
  final bool selected;
  final bool exclusive;
  final bool enabled;
  final VoidCallback onTap;

  @override
  Widget build(BuildContext context) {
    final colors = AppColors.of(context);
    final icon = exclusive
        ? (selected ? Icons.radio_button_checked : Icons.radio_button_unchecked)
        : (selected ? Icons.check_box : Icons.check_box_outline_blank);
    return Semantics(
      container: true,
      checked: selected,
      inMutuallyExclusiveGroup: exclusive,
      enabled: enabled,
      label: label,
      onTap: enabled ? onTap : null,
      child: ExcludeSemantics(
        child: InkWell(
          onTap: enabled ? onTap : null,
          borderRadius: BorderRadius.circular(AppRadius.md),
          child: ConstrainedBox(
            constraints: const BoxConstraints(minHeight: 48),
            child: Padding(
              padding: const EdgeInsets.symmetric(
                vertical: AppSpacing.xs,
                horizontal: AppSpacing.xxs,
              ),
              child: Row(
                children: [
                  Icon(
                    icon,
                    color: enabled ? colors.primary : colors.onSurfaceVariant,
                  ),
                  const SizedBox(width: AppSpacing.sm),
                  Expanded(
                    child: Text(
                      label,
                      style: Theme.of(context).textTheme.bodyLarge,
                    ),
                  ),
                ],
              ),
            ),
          ),
        ),
      ),
    );
  }
}
