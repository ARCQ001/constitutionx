/// Dialog, bottom sheet and snackbar — REQ-DS-003.
///
/// Grouped because they are one concern: transient surfaces presented over the
/// current screen. Feature code calls these helpers; a raw `AlertDialog`,
/// `BottomSheet` or `SnackBar` in a feature is a merge blocker (REQ-DS-005).
library;

import 'package:flutter/material.dart';

import '../../core/theme/app_colors.dart';
import '../../core/theme/app_motion.dart';
import '../../core/theme/app_spacing.dart';
import '../../core/theme/app_typography.dart';
import 'app_button.dart';

/// A dialog with a title, body and up to two actions — REQ-DS-003.
abstract final class AppDialog {
  /// Returns `true` when the confirming action was taken, `false` when
  /// dismissed, and `null` when the barrier was tapped.
  static Future<bool?> show(
    BuildContext context, {
    required String title,
    required String message,
    String confirmLabel = 'OK',
    String? cancelLabel,
    bool isDestructive = false,
  }) {
    final colors = AppColors.of(context);
    return showDialog<bool>(
      context: context,
      builder: (dialogContext) => AlertDialog(
        backgroundColor: colors.surface,
        shape: RoundedRectangleBorder(
          borderRadius: BorderRadius.circular(AppRadius.lg),
        ),
        title: Text(
          title,
          style: AppTypography.titleLarge.copyWith(color: colors.onSurface),
        ),
        content: Text(
          message,
          style: AppTypography.bodyMedium.copyWith(
            color: colors.onSurfaceVariant,
          ),
        ),
        actions: [
          if (cancelLabel != null)
            AppButton(
              label: cancelLabel,
              variant: AppButtonVariant.tertiary,
              onPressed: () => Navigator.of(dialogContext).pop(false),
            ),
          AppButton(
            label: confirmLabel,
            variant: isDestructive
                ? AppButtonVariant.destructive
                : AppButtonVariant.primary,
            onPressed: () => Navigator.of(dialogContext).pop(true),
          ),
        ],
      ),
    );
  }
}

/// A bottom sheet with a drag handle, safe-area aware and scrollable
/// — REQ-DS-003.
abstract final class AppBottomSheet {
  static Future<T?> show<T>(
    BuildContext context, {
    required WidgetBuilder builder,
    String? semanticLabel,
  }) {
    final colors = AppColors.of(context);
    return showModalBottomSheet<T>(
      context: context,
      backgroundColor: colors.surface,
      isScrollControlled: true,
      useSafeArea: true,
      shape: const RoundedRectangleBorder(
        borderRadius: BorderRadius.vertical(top: Radius.circular(AppRadius.lg)),
      ),
      builder: (sheetContext) => Semantics(
        label: semanticLabel,
        child: SafeArea(
          child: Column(
            mainAxisSize: MainAxisSize.min,
            children: [
              // Decorative: the sheet is dismissed by gesture or by an action
              // inside it, so the handle itself is not a control.
              ExcludeSemantics(
                child: Padding(
                  padding: const EdgeInsets.symmetric(vertical: AppSpacing.sm),
                  child: Container(
                    height: 4,
                    width: 40,
                    decoration: BoxDecoration(
                      color: colors.outline.withValues(
                        alpha: AppOpacity.border,
                      ),
                      borderRadius: BorderRadius.circular(AppRadius.pill),
                    ),
                  ),
                ),
              ),
              Flexible(child: builder(sheetContext)),
            ],
          ),
        ),
      ),
    );
  }
}

enum AppSnackbarTone { success, error, info }

/// Transient confirmation — REQ-DS-003: success, error and info variants.
abstract final class AppSnackbar {
  static void show(
    BuildContext context, {
    required String message,
    AppSnackbarTone tone = AppSnackbarTone.info,
    String? actionLabel,
    VoidCallback? onAction,
  }) {
    final colors = AppColors.of(context);
    final (icon, background, foreground) = switch (tone) {
      AppSnackbarTone.success => (
        Icons.check_circle_outline,
        colors.success,
        colors.onSuccess,
      ),
      AppSnackbarTone.error => (
        Icons.error_outline,
        colors.error,
        colors.onError,
      ),
      AppSnackbarTone.info => (Icons.info_outline, colors.info, colors.onInfo),
    };

    ScaffoldMessenger.of(context)
      ..hideCurrentSnackBar()
      ..showSnackBar(
        SnackBar(
          backgroundColor: background,
          behavior: SnackBarBehavior.floating,
          shape: RoundedRectangleBorder(
            borderRadius: BorderRadius.circular(AppRadius.md),
          ),
          content: Row(
            children: [
              // REQ-A11Y-006: tone is carried by an icon as well as colour.
              Icon(icon, size: AppIconSize.md, color: foreground),
              const SizedBox(width: AppSpacing.xs),
              Expanded(
                child: Text(
                  message,
                  style: AppTypography.bodySmall.copyWith(color: foreground),
                ),
              ),
            ],
          ),
          action: actionLabel == null || onAction == null
              ? null
              : SnackBarAction(
                  label: actionLabel,
                  textColor: foreground,
                  onPressed: onAction,
                ),
        ),
      );
  }
}
