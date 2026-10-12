/// The queue's state, said plainly — section 31 (REQ-CACHE-007); ADR 0014.
///
/// Four distinct messages, never merged: updates waiting to sync (with why the
/// last try stopped, if it did), updates that could not be saved (shown until
/// the user retries or discards them — never dropped silently), and nothing at
/// all when everything has reached the server. Discarding asks first.
library;

import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../../core/errors/app_error.dart';
import '../../../core/theme/app_colors.dart';
import '../../../core/theme/app_spacing.dart';
import '../../../shared/components/app_button.dart';
import '../../../shared/components/app_card.dart';
import '../../../shared/components/app_overlays.dart';
import '../application/progress_controller.dart';

class SyncStatusCard extends ConsumerWidget {
  const SyncStatusCard({super.key});

  static String updates(int count) =>
      count == 1 ? '1 update' : '$count updates';

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final state = ref.watch(progressControllerProvider);
    final waiting = state.waiting.length;
    final failed = state.failed.length;
    if (waiting == 0 && failed == 0) return const SizedBox.shrink();
    final controller = ref.read(progressControllerProvider.notifier);
    final colors = AppColors.of(context);
    final textTheme = Theme.of(context).textTheme;
    final problem = state.syncProblem;
    return AppCard(
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Semantics(
            header: true,
            child: Text('Syncing', style: textTheme.titleMedium),
          ),
          if (waiting > 0) ...[
            const SizedBox(height: AppSpacing.xs),
            Text(
              '${updates(waiting)} saved on this device, waiting to sync.',
              style: textTheme.bodyMedium,
            ),
            if (problem != null)
              Text(
                _why(problem),
                style: textTheme.bodySmall?.copyWith(
                  color: colors.onSurfaceVariant,
                ),
              ),
          ],
          if (failed > 0) ...[
            const SizedBox(height: AppSpacing.xs),
            Text(
              "${updates(failed)} couldn't be saved. Try again, or discard "
              '${failed == 1 ? 'it' : 'them'}.',
              style: textTheme.bodyMedium?.copyWith(color: colors.error),
            ),
          ],
          const SizedBox(height: AppSpacing.sm),
          Wrap(
            spacing: AppSpacing.xs,
            runSpacing: AppSpacing.xs,
            children: [
              AppButton(
                label: 'Sync now',
                icon: Icons.sync,
                variant: AppButtonVariant.secondary,
                onPressed: controller.retryAll,
              ),
              if (failed > 0)
                AppButton(
                  label: 'Discard',
                  icon: Icons.delete_outline,
                  variant: AppButtonVariant.tertiary,
                  onPressed: () => _discard(context, controller, failed),
                ),
            ],
          ),
        ],
      ),
    );
  }

  static String _why(AppError problem) => switch (problem.code) {
    // Sending happens only while the app is open (no background sync, no
    // connectivity listener), so no text promises more.
    AppErrorCode.offline =>
      "You're offline. They're sent again while the app is open, or when "
          'you tap Sync now.',
    AppErrorCode.rateLimited =>
      "Too many updates at once. They're sent again once the server's wait "
          'is over.',
    AppErrorCode.authSessionExpired =>
      'Your session ended. They will sync after you sign in again.',
    _ =>
      "The learning service is not answering. They're sent again while the "
          'app is open.',
  };

  static Future<void> _discard(
    BuildContext context,
    ProgressController controller,
    int failed,
  ) async {
    final confirmed = await AppDialog.show(
      context,
      title: 'Discard ${updates(failed)}?',
      message:
          "${failed == 1 ? 'This update' : 'These updates'} couldn't be "
          'saved and will be removed from this device. Your other progress '
          'stays.',
      confirmLabel: 'Discard',
      cancelLabel: 'Keep',
      isDestructive: true,
    );
    if (confirmed ?? false) await controller.discardFailed();
  }
}
