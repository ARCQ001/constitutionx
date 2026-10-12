/// A graded attempt — section 22 (REQ-QZ-003); spec v3.4 REQ-QZ-006.
///
/// Everything here is the server's: the score, the counts, the XP the attempt
/// earned when it was recorded, and per question whether it was right, with
/// the submitted choice, the correct answer and the explanation it was graded
/// against. An attempt recorded before attempt history existed shows its score
/// and says its details are not available — nothing is filled in from the quiz
/// as it is now. Correctness is carried by an icon and words, not colour alone.
library;

import 'package:flutter/material.dart';

import '../../../core/theme/app_colors.dart';
import '../../../core/theme/app_spacing.dart';
import '../../../shared/components/app_button.dart';
import '../../../shared/components/app_card.dart';
import '../domain/quiz.dart';

class QuizResultView extends StatelessWidget {
  const QuizResultView({
    required this.result,
    required this.quiz,
    required this.replayed,
    required this.onTakeAgain,
    required this.onDone,
    super.key,
  });

  final QuizAttemptResult result;

  /// The quiz as loaded, to name options and prompts; may have changed since.
  final QuizDetail? quiz;
  final bool replayed;
  final VoidCallback onTakeAgain;
  final VoidCallback onDone;

  static String percent(double score) =>
      score == score.roundToDouble() ? '${score.round()}%' : '$score%';

  @override
  Widget build(BuildContext context) {
    final textTheme = Theme.of(context).textTheme;
    final questions = {
      for (final q in quiz?.questions ?? <QuizQuestion>[]) q.id: q,
    };
    return ListView(
      padding: const EdgeInsets.all(AppSpacing.md),
      children: [
        Semantics(
          liveRegion: true,
          child: AppCard(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Semantics(
                  header: true,
                  child: Text('Your result', style: textTheme.titleMedium),
                ),
                const SizedBox(height: AppSpacing.xs),
                Text(percent(result.score), style: textTheme.displaySmall),
                Text(
                  '${result.correct} of ${result.total} correct',
                  style: textTheme.bodyLarge,
                ),
                if (result.xpAwarded > 0)
                  Text(
                    replayed
                        ? 'This attempt earned ${result.xpAwarded} XP.'
                        : 'You earned ${result.xpAwarded} XP.',
                    style: textTheme.bodyMedium,
                  ),
              ],
            ),
          ),
        ),
        const SizedBox(height: AppSpacing.md),
        if (!result.historyAvailable)
          AppCard(
            child: Text(
              "The answers and explanations for this attempt aren't available: "
              'it was recorded before they were kept.',
              style: textTheme.bodyMedium,
            ),
          )
        else
          for (final (index, answer) in result.answers.indexed)
            Padding(
              padding: const EdgeInsets.only(bottom: AppSpacing.sm),
              child: _AnswerCard(
                number: index + 1,
                answer: answer,
                question: questions[answer.questionId],
              ),
            ),
        const SizedBox(height: AppSpacing.md),
        AppButton(
          label: 'Take the quiz again',
          icon: Icons.replay,
          onPressed: onTakeAgain,
          isFullWidth: true,
        ),
        const SizedBox(height: AppSpacing.xs),
        AppButton(
          label: 'Back to quizzes',
          variant: AppButtonVariant.tertiary,
          onPressed: onDone,
          isFullWidth: true,
        ),
      ],
    );
  }
}

class _AnswerCard extends StatelessWidget {
  const _AnswerCard({
    required this.number,
    required this.answer,
    required this.question,
  });

  final int number;
  final AnswerResult answer;
  final QuizQuestion? question;

  String _describe(Choice? choice) => switch (choice) {
    null => 'Not available',
    BooleanChoice(:final value) => value ? 'True' : 'False',
    OptionsChoice(:final optionIds) => [
      for (final id in optionIds)
        question?.options.where((o) => o.id == id).firstOrNull?.text ??
            'An option no longer in this quiz',
    ].join('; '),
  };

  @override
  Widget build(BuildContext context) {
    final colors = AppColors.of(context);
    final textTheme = Theme.of(context).textTheme;
    final right = answer.isCorrect;
    final explanation = answer.explanation;
    return AppCard(
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Text('Question $number', style: textTheme.labelLarge),
          if (question != null)
            Text(question!.prompt, style: textTheme.titleSmall),
          const SizedBox(height: AppSpacing.xs),
          Row(
            children: [
              Icon(
                right ? Icons.check_circle_outline : Icons.highlight_off,
                color: right ? colors.success : colors.error,
              ),
              const SizedBox(width: AppSpacing.xs),
              Flexible(
                child: Text(
                  right ? 'Correct' : 'Not correct',
                  style: textTheme.bodyLarge,
                ),
              ),
            ],
          ),
          const SizedBox(height: AppSpacing.xs),
          Text(
            'Your answer: ${_describe(answer.given)}',
            style: textTheme.bodyMedium,
          ),
          if (!right && answer.correct != null)
            Text(
              'Correct answer: ${_describe(answer.correct)}',
              style: textTheme.bodyMedium,
            ),
          if (explanation != null) ...[
            const SizedBox(height: AppSpacing.xs),
            Text(explanation, style: textTheme.bodyMedium),
          ],
        ],
      ),
    );
  }
}
