/// Buttons — REQ-DS-003.
///
/// Covers primary, secondary, tertiary, destructive and icon variants, plus the
/// loading and disabled states. Feature code uses these; a raw
/// `ElevatedButton`/`TextButton` in a feature is a merge blocker (REQ-DS-005).
library;

import 'package:flutter/material.dart';

import '../../core/theme/app_colors.dart';
import '../../core/theme/app_motion.dart';
import '../../core/theme/app_spacing.dart';
import '../../core/theme/app_typography.dart';

enum AppButtonVariant { primary, secondary, tertiary, destructive }

/// A button whose colour, size and motion come entirely from tokens.
///
/// While [isLoading] the button keeps its width and shows a spinner in place of
/// the label, so pressing it does not make the layout jump (REQ-UIX-008).
class AppButton extends StatelessWidget {
  const AppButton({
    required this.label,
    required this.onPressed,
    this.variant = AppButtonVariant.primary,
    this.icon,
    this.isLoading = false,
    this.isFullWidth = false,
    super.key,
  });

  final String label;

  /// `null` disables the button. A loading button is also non-interactive.
  final VoidCallback? onPressed;
  final AppButtonVariant variant;
  final IconData? icon;
  final bool isLoading;
  final bool isFullWidth;

  bool get _isEnabled => onPressed != null && !isLoading;

  /// Only a genuinely disabled button is dimmed. A loading button is also
  /// non-interactive, but stays at full strength: it reads as "working" rather
  /// than "unavailable" (REQ-DS-003), and dimming it dropped the spinner to
  /// about 2:1 against its own fill, under the REQ-A11Y-002 3:1 floor.
  bool get _isDimmed => onPressed == null && !isLoading;

  @override
  Widget build(BuildContext context) {
    final colors = AppColors.of(context);
    final (background, foreground) = _palette(colors);

    final child = isLoading
        ? SizedBox(
            height: AppIconSize.md,
            width: AppIconSize.md,
            child: CircularProgressIndicator(strokeWidth: 2, color: foreground),
          )
        : Row(
            mainAxisSize: MainAxisSize.min,
            children: [
              if (icon != null) ...[
                Icon(icon, size: AppIconSize.sm, color: foreground),
                const SizedBox(width: AppSpacing.xs),
              ],
              Flexible(
                child: Text(
                  label,
                  style: AppTypography.labelLarge.copyWith(color: foreground),
                  overflow: TextOverflow.ellipsis,
                ),
              ),
            ],
          );

    return Semantics(
      button: true,
      enabled: _isEnabled,
      // The spinner has no text, so the label must still reach a screen reader.
      label: isLoading ? '$label, loading' : label,
      excludeSemantics: true,
      child: Opacity(
        opacity: _isDimmed ? AppOpacity.disabled : 1,
        child: Material(
          color: background,
          borderRadius: BorderRadius.circular(AppRadius.md),
          child: InkWell(
            onTap: _isEnabled ? onPressed : null,
            borderRadius: BorderRadius.circular(AppRadius.md),
            splashColor: foreground.withValues(alpha: AppOpacity.pressed),
            highlightColor: foreground.withValues(alpha: AppOpacity.hover),
            child: Container(
              constraints: const BoxConstraints(
                minHeight: AppTouchTarget.minimum,
                minWidth: AppTouchTarget.minimum,
              ),
              width: isFullWidth ? double.infinity : null,
              padding: const EdgeInsets.symmetric(
                horizontal: AppSpacing.lg,
                vertical: AppSpacing.sm,
              ),
              decoration: variant == AppButtonVariant.secondary
                  ? BoxDecoration(
                      borderRadius: BorderRadius.circular(AppRadius.md),
                      border: Border.all(color: colors.outline),
                    )
                  : null,
              alignment: Alignment.center,
              child: child,
            ),
          ),
        ),
      ),
    );
  }

  (Color, Color) _palette(AppColorScheme colors) => switch (variant) {
    AppButtonVariant.primary => (colors.primary, colors.onPrimary),
    AppButtonVariant.secondary => (Colors.transparent, colors.primary),
    AppButtonVariant.tertiary => (Colors.transparent, colors.primary),
    AppButtonVariant.destructive => (colors.error, colors.onError),
  };
}

/// An icon-only button. Keeps the 48 dp target REQ-A11Y-003 requires even
/// though the glyph is smaller, and demands a semantic label because there is
/// no visible text to read.
class AppIconButton extends StatelessWidget {
  const AppIconButton({
    required this.icon,
    required this.semanticLabel,
    required this.onPressed,
    super.key,
  });

  final IconData icon;
  final String semanticLabel;
  final VoidCallback? onPressed;

  @override
  Widget build(BuildContext context) {
    final colors = AppColors.of(context);
    return Semantics(
      button: true,
      enabled: onPressed != null,
      label: semanticLabel,
      excludeSemantics: true,
      child: InkWell(
        onTap: onPressed,
        borderRadius: BorderRadius.circular(AppRadius.pill),
        child: Container(
          constraints: const BoxConstraints(
            minHeight: AppTouchTarget.minimum,
            minWidth: AppTouchTarget.minimum,
          ),
          alignment: Alignment.center,
          child: Opacity(
            opacity: onPressed != null ? 1 : AppOpacity.disabled,
            child: Icon(icon, size: AppIconSize.md, color: colors.onSurface),
          ),
        ),
      ),
    );
  }
}
