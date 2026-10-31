/// A role-play session — section 19 (REQ-RP-003 to 015), REQ-UIX-008.
///
/// Starts or resumes the server's session for one scenario. The simulation
/// notice is always visible (REQ-RP-009). Each decision shows its outcome
/// with sources; the current situation offers its options; a completed
/// session shows the server's score, what the score means (REQ-RP-015) and
/// the XP the server awarded. A lost answer offers "Try again" with the same
/// choice and key; a refused one offers "Reload".
library;

import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../../core/theme/app_colors.dart';
import '../../../core/theme/app_spacing.dart';
import '../../../core/theme/app_typography.dart';
import '../../../shared/components/app_button.dart';
import '../../../shared/components/app_card.dart';
import '../../../shared/components/app_error_state.dart';
import '../../../shared/components/app_progress_indicator.dart';
import '../application/role_play_controllers.dart';
import '../domain/role_play.dart';
import 'custom_decision_card.dart';
import 'role_play_step_card.dart';

class RolePlaySessionScreen extends ConsumerStatefulWidget {
  const RolePlaySessionScreen({required this.scenarioId, super.key});

  final String scenarioId;

  @override
  ConsumerState<RolePlaySessionScreen> createState() => _SessionState();
}

class _SessionState extends ConsumerState<RolePlaySessionScreen> {
  RolePlaySessionController get _controller =>
      ref.read(rolePlaySessionProvider(widget.scenarioId).notifier);

  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (mounted) _controller.start();
    });
  }

  @override
  Widget build(BuildContext context) {
    final state = ref.watch(rolePlaySessionProvider(widget.scenarioId));
    final title = switch (state) {
      RolePlayReady(:final session) => session.scenario.displayTitle,
      _ => 'Role Play',
    };
    return Scaffold(
      appBar: AppBar(title: Text(title)),
      body: SafeArea(
        child: switch (state) {
          RolePlayStarting() => const Center(
            child: AppCircularProgress(semanticLabel: 'Starting the scenario'),
          ),
          RolePlayFailed(:final message, :final retryable) => AppErrorState(
            message: message,
            onRetry: retryable ? _controller.start : null,
          ),
          final RolePlayReady ready => _SessionBody(
            ready: ready,
            onChoose: _controller.choose,
            onReload: _controller.start,
          ),
        },
      ),
    );
  }
}

class _SessionBody extends StatelessWidget {
  const _SessionBody({
    required this.ready,
    required this.onChoose,
    required this.onReload,
  });

  final RolePlayReady ready;
  final void Function(String optionId) onChoose;
  final VoidCallback onReload;

  @override
  Widget build(BuildContext context) {
    final session = ready.session;
    final node = session.currentNode;
    return ListView(
      padding: const EdgeInsets.all(AppSpacing.md),
      children: [
        _Notice(text: session.notice),
        const SizedBox(height: AppSpacing.md),
        for (final (index, step) in session.steps.indexed) ...[
          RolePlayStepCard(step: step, number: index + 1),
          const SizedBox(height: AppSpacing.sm),
        ],
        if (session.isCompleted)
          _Completed(session: session, xp: ready.lastXp)
        else if (node != null) ...[
          _Situation(node: node, ready: ready, onChoose: onChoose),
          if (session.customDecisions) ...[
            const SizedBox(height: AppSpacing.md),
            CustomDecisionCard(
              sessionId: session.id,
              scenarioId: session.scenario.id,
            ),
          ],
        ],
        if (ready.error case final error?) ...[
          const SizedBox(height: AppSpacing.sm),
          Text(
            error.message,
            textAlign: TextAlign.center,
            style: AppTypography.bodyMedium.copyWith(
              color: AppColors.of(context).error,
            ),
          ),
          const SizedBox(height: AppSpacing.xs),
          AppButton(
            label: error.isRetryable ? 'Try again' : 'Reload',
            icon: Icons.refresh,
            variant: AppButtonVariant.secondary,
            onPressed: error.isRetryable
                ? () => onChoose(ready.pendingOption!)
                : onReload,
          ),
        ],
      ],
    );
  }
}

class _Notice extends StatelessWidget {
  const _Notice({required this.text});

  final String text;

  @override
  Widget build(BuildContext context) {
    final colors = AppColors.of(context);
    return Semantics(
      container: true,
      label: text,
      child: ExcludeSemantics(
        child: Row(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Icon(Icons.info_outline, size: 18, color: colors.info),
            const SizedBox(width: AppSpacing.xs),
            Expanded(
              child: Text(
                text,
                style: AppTypography.bodySmall.copyWith(
                  color: colors.onSurfaceVariant,
                ),
              ),
            ),
          ],
        ),
      ),
    );
  }
}

class _Situation extends StatelessWidget {
  const _Situation({
    required this.node,
    required this.ready,
    required this.onChoose,
  });

  final RolePlayNode node;
  final RolePlayReady ready;
  final void Function(String optionId) onChoose;

  @override
  Widget build(BuildContext context) {
    final colors = AppColors.of(context);
    return AppCard(
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          Semantics(
            header: true,
            child: Text(
              'The situation',
              style: AppTypography.labelMedium.copyWith(
                color: colors.onSurfaceVariant,
              ),
            ),
          ),
          const SizedBox(height: AppSpacing.xxs),
          Text(
            node.situation ?? '',
            style: AppTypography.bodyLarge.copyWith(color: colors.onSurface),
          ),
          const SizedBox(height: AppSpacing.md),
          for (final option in node.options) ...[
            AppButton(
              label: option.title ?? option.action ?? 'Option',
              variant: AppButtonVariant.secondary,
              isFullWidth: true,
              isLoading: ready.sending && ready.pendingOption == option.id,
              onPressed: ready.sending ? null : () => onChoose(option.id),
            ),
            if (option.action case final action? when option.title != null)
              Padding(
                padding: const EdgeInsets.fromLTRB(
                  AppSpacing.xs,
                  AppSpacing.xxs,
                  AppSpacing.xs,
                  0,
                ),
                child: Text(
                  action,
                  style: AppTypography.bodySmall.copyWith(
                    color: colors.onSurfaceVariant,
                  ),
                ),
              ),
            const SizedBox(height: AppSpacing.sm),
          ],
        ],
      ),
    );
  }
}

class _Completed extends StatelessWidget {
  const _Completed({required this.session, required this.xp});

  final RolePlaySession session;
  final int xp;

  @override
  Widget build(BuildContext context) {
    final colors = AppColors.of(context);
    return AppCard(
      semanticLabel:
          'Scenario complete. Session score ${session.score}.'
          '${xp > 0 ? ' $xp XP earned.' : ''}',
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Text(
            'Scenario complete',
            style: AppTypography.titleLarge.copyWith(color: colors.onSurface),
          ),
          const SizedBox(height: AppSpacing.xs),
          Text(
            'Session score: ${session.score}',
            style: AppTypography.titleMedium.copyWith(color: colors.primary),
          ),
          if (xp > 0) ...[
            const SizedBox(height: AppSpacing.xxs),
            Text(
              '+$xp XP',
              style: AppTypography.labelLarge.copyWith(color: colors.success),
            ),
          ],
          if (session.summary case final summary?) ...[
            const SizedBox(height: AppSpacing.sm),
            Text(
              'Educational points: ${summary.educationalPoints}',
              style: AppTypography.labelLarge,
            ),
            if (summary.writtenByVerdict.isNotEmpty)
              Text(
                'Written decisions assessed: '
                '${summary.writtenByVerdict.values.fold(0, (a, b) => a + b)}',
                style: AppTypography.bodyMedium,
              ),
            if (summary.learned.isNotEmpty) ...[
              const SizedBox(height: AppSpacing.xs),
              Text('What you learned', style: AppTypography.labelLarge),
              for (final line in summary.learned)
                Text('• $line', style: AppTypography.bodySmall),
            ],
          ],
          const SizedBox(height: AppSpacing.xs),
          Text(
            session.scoreMeaning,
            style: AppTypography.bodySmall.copyWith(
              color: colors.onSurfaceVariant,
            ),
          ),
        ],
      ),
    );
  }
}
