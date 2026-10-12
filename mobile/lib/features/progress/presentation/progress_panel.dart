/// Progress on one Article or Learn module — section 24, section 31; ADR 0014.
///
/// Shows what the server has confirmed separately from what is only waiting on
/// this device, and never presents queued work as done:
///
/// - confirmed complete → "Completed";
/// - a completion waiting to sync → "Saved on this device — waiting to sync";
/// - an event that could not be saved → says so and points to Home;
/// - otherwise "Mark as complete", an explicit action. Opening the screen only
///   records "started" (no XP), and only when nothing is known for the item.
///
/// XP a newly confirmed event earned is announced once; a replay never is.
library;

import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../../core/theme/app_colors.dart';
import '../../../core/theme/app_spacing.dart';
import '../../../shared/components/app_badge.dart';
import '../../../shared/components/app_button.dart';
import '../../../shared/components/app_card.dart';
import '../../../shared/components/app_overlays.dart';
import '../../../shared/models/view_state.dart';
import '../application/progress_controller.dart';
import '../application/progress_state.dart';
import '../domain/progress.dart';

class ProgressPanel extends ConsumerStatefulWidget {
  const ProgressPanel({required this.item, required this.noun, super.key});

  final ContentKey item;

  /// "Article" or "module", for the words on screen.
  final String noun;

  @override
  ConsumerState<ProgressPanel> createState() => _ProgressPanelState();
}

class _ProgressPanelState extends ConsumerState<ProgressPanel> {
  bool _startRecorded = false;
  bool _completing = false;

  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (!mounted) return;
      final state = ref.read(progressControllerProvider);
      if (state.items is ViewInitial<int>) {
        unawaited(ref.read(progressControllerProvider.notifier).load());
      }
      _maybeRecordStart(state);
    });
  }

  /// Opening records "started" once, and only when nothing is known for the
  /// item: never a completion, never XP.
  void _maybeRecordStart(ProgressState state) {
    if (_startRecorded || state.items is! ViewSuccess<int>) return;
    final item = state.itemOf(widget.item);
    _startRecorded = true;
    if (item.confirmed != null || item.queued != null || item.failed) return;
    unawaited(
      ref
          .read(progressControllerProvider.notifier)
          .record(widget.item, ProgressEventType.started),
    );
  }

  Future<void> _complete() async {
    if (_completing) return;
    setState(() => _completing = true);
    final recorded = await ref
        .read(progressControllerProvider.notifier)
        .record(widget.item, ProgressEventType.completed);
    if (!mounted) return;
    setState(() => _completing = false);
    if (!recorded) {
      AppSnackbar.show(
        context,
        message: "Your progress can't be saved right now. Sign in again.",
        tone: AppSnackbarTone.error,
      );
    }
  }

  @override
  Widget build(BuildContext context) {
    ref.listen(progressControllerProvider, (previous, next) {
      if (previous?.items is! ViewSuccess<int> &&
          next.items is ViewSuccess<int>) {
        _maybeRecordStart(next);
      }
      if (next.award.sequence > (previous?.award.sequence ?? 0)) {
        AppSnackbar.show(
          context,
          message: 'Saved. You earned ${next.award.xp} XP.',
          tone: AppSnackbarTone.success,
        );
      }
    });
    final item = ref.watch(
      progressControllerProvider.select((s) => s.itemOf(widget.item)),
    );
    return AppCard(
      child: _PanelBody(
        item: item,
        noun: widget.noun,
        completing: _completing,
        onComplete: _complete,
      ),
    );
  }
}

class _PanelBody extends StatelessWidget {
  const _PanelBody({
    required this.item,
    required this.noun,
    required this.completing,
    required this.onComplete,
  });

  final ItemProgress item;
  final String noun;
  final bool completing;
  final VoidCallback onComplete;

  @override
  Widget build(BuildContext context) {
    final colors = AppColors.of(context);
    final textTheme = Theme.of(context).textTheme;
    final detail = textTheme.bodyMedium?.copyWith(
      color: colors.onSurfaceVariant,
    );
    final children = <Widget>[];
    if (item.isConfirmedComplete) {
      children.add(
        Semantics(
          label: 'You have completed this $noun.',
          child: const ExcludeSemantics(
            child: AppBadge(kind: AppBadgeKind.completed),
          ),
        ),
      );
    } else if (item.queued == ProgressEventType.completed) {
      children.add(
        Semantics(
          liveRegion: true,
          child: Text(
            'Marked complete. Saved on this device — waiting to sync.',
            style: detail,
          ),
        ),
      );
    } else {
      if (item.confirmed == ProgressStatus.inProgress) {
        children.add(Text('In progress.', style: detail));
        children.add(const SizedBox(height: AppSpacing.xs));
      }
      children.add(
        AppButton(
          label: 'Mark as complete',
          icon: Icons.check,
          isLoading: completing,
          onPressed: completing ? null : onComplete,
          isFullWidth: true,
        ),
      );
    }
    if (item.failed) {
      children.addAll([
        const SizedBox(height: AppSpacing.xs),
        Text(
          "An update for this $noun couldn't be saved. Review it on Home.",
          style: textTheme.bodyMedium?.copyWith(color: colors.error),
        ),
      ]);
    }
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        Semantics(
          header: true,
          child: Text('Your progress', style: textTheme.titleMedium),
        ),
        const SizedBox(height: AppSpacing.xs),
        ...children,
      ],
    );
  }
}
