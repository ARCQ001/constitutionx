/// Error state — REQ-DS-003, REQ-UIX-010, REQ-ERR-003.
///
/// REQ-UIX-010 requires a human message and a retry or alternative action, and
/// forbids a raw error code as the headline. The caller passes a message drawn
/// from the section 34 catalog; this component never formats an exception.
library;

import 'package:flutter/material.dart';

import '../../core/theme/app_colors.dart';
import '../../core/theme/app_spacing.dart';
import '../../core/theme/app_typography.dart';
import 'app_button.dart';

class AppErrorState extends StatelessWidget {
  const AppErrorState({
    required this.message,
    this.title = 'Something went wrong',
    this.onRetry,
    this.retryLabel = 'Try again',
    this.retryIcon = Icons.refresh,
    super.key,
  });

  /// A user-safe message. See core/errors/app_error.dart.
  final String message;
  final String title;

  /// The action. When the failure is not retryable, REQ-ERR-003 still expects
  /// a next action: the screen supplies it here with its own [retryLabel] and
  /// [retryIcon], as Articles does with "Sign in" (ADR 0007).
  final VoidCallback? onRetry;
  final String retryLabel;
  final IconData retryIcon;

  @override
  Widget build(BuildContext context) {
    final colors = AppColors.of(context);
    return Center(
      child: SingleChildScrollView(
        padding: const EdgeInsets.all(AppSpacing.lg),
        child: Column(
          mainAxisSize: MainAxisSize.min,
          children: [
            // REQ-A11Y-006: failure is not signalled by colour alone. There is
            // an icon and a heading as well.
            Icon(
              Icons.error_outline,
              size: AppIconSize.hero,
              color: colors.error,
            ),
            const SizedBox(height: AppSpacing.md),
            Semantics(
              header: true,
              child: Text(
                title,
                style: AppTypography.titleMedium.copyWith(
                  color: colors.onSurface,
                ),
                textAlign: TextAlign.center,
              ),
            ),
            const SizedBox(height: AppSpacing.xs),
            Text(
              message,
              style: AppTypography.bodyMedium.copyWith(
                color: colors.onSurfaceVariant,
              ),
              textAlign: TextAlign.center,
            ),
            if (onRetry != null) ...[
              const SizedBox(height: AppSpacing.lg),
              AppButton(
                label: retryLabel,
                onPressed: onRetry,
                icon: retryIcon,
                isFullWidth: true,
              ),
            ],
          ],
        ),
      ),
    );
  }
}
