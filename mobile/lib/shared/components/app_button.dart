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
/// By default the button sizes to its content (at least the 48 dp touch
/// target); with [isFullWidth] it stretches to the available width. It never
/// grows vertically beyond its content.
///
/// While [isLoading] the button keeps its size and shows a spinner in place of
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

  /// Stretches the button to the available width. Needs a bounded width, as
  /// any full-width layout does; off, the button sizes to its content.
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

    // The label is always laid out — hidden, not removed, while loading — and
    // the spinner always has its slot reserved, so both states measure the
    // same and the button does not resize when it starts loading.
    final child = Stack(
      alignment: Alignment.center,
      children: [
        Visibility(
          visible: !isLoading,
          maintainSize: true,
          maintainAnimation: true,
          maintainState: true,
          child: Row(
            mainAxisSize: isFullWidth ? MainAxisSize.max : MainAxisSize.min,
            mainAxisAlignment: MainAxisAlignment.center,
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
          ),
        ),
        SizedBox.square(
          dimension: AppIconSize.md,
          child: isLoading
              ? CircularProgressIndicator(strokeWidth: 2, color: foreground)
              : null,
        ),
      ],
    );

    return Semantics(
      button: true,
      enabled: _isEnabled,
      // The spinner has no text, so the label must still reach a screen reader.
      label: isLoading ? '$label, loading' : label,
      excludeSemantics: true,
      // excludeSemantics drops the InkWell's tap, so it is given here.
      onTap: _isEnabled ? onPressed : null,
      child: Opacity(
        opacity: _isDimmed ? AppOpacity.disabled : 1,
        child: Material(
          color: background,
          borderRadius: BorderRadius.circular(AppRadius.pill),
          child: InkWell(
            onTap: _isEnabled ? onPressed : null,
            borderRadius: BorderRadius.circular(AppRadius.pill),
            splashColor: foreground.withValues(alpha: AppOpacity.pressed),
            highlightColor: foreground.withValues(alpha: AppOpacity.hover),
            child: Container(
              constraints: const BoxConstraints(
                minHeight: AppTouchTarget.minimum,
                minWidth: AppTouchTarget.minimum,
              ),
              padding: const EdgeInsets.symmetric(
                horizontal: AppSpacing.lg,
                vertical: AppSpacing.sm,
              ),
              decoration: variant == AppButtonVariant.secondary
                  ? BoxDecoration(
                      borderRadius: BorderRadius.circular(AppRadius.pill),
                      border: Border.all(color: colors.outline),
                    )
                  : null,
              // No `alignment` here: it made the Container expand to every
              // bounded constraint it was offered, so the button filled its
              // parent in both axes and isFullWidth had no effect.
              child: child,
            ),
          ),
        ),
      ),
    );
  }

  (Color, Color) _palette(AppColorScheme colors) => switch (variant) {
    // The main call to action is the muted gold accent with navy text.
    AppButtonVariant.primary => (colors.secondary, colors.onSecondary),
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
      // excludeSemantics drops the InkWell's tap, so it is given here.
      onTap: onPressed,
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
