/// Text field — REQ-DS-003: label, hint, error, helper, prefix/suffix, counter.
///
/// A form can also give it autofill hints, a keyboard action with its submit
/// callback, and an interactive suffix such as a show-password toggle. For
/// credentials the form turns off autocorrect and suggestions, so the keyboard
/// neither changes nor learns what is typed (ADR 0011, F12).
library;

import 'package:flutter/material.dart';

import '../../core/theme/app_colors.dart';
import '../../core/theme/app_motion.dart';
import '../../core/theme/app_spacing.dart';
import '../../core/theme/app_typography.dart';

class AppTextField extends StatelessWidget {
  const AppTextField({
    required this.label,
    this.controller,
    this.hint,
    this.helper,
    this.errorText,
    this.prefixIcon,
    this.suffixIcon,
    this.suffix,
    this.maxLength,
    this.obscureText = false,
    this.keyboardType,
    this.onChanged,
    this.autofillHints,
    this.textInputAction,
    this.onSubmitted,
    this.autocorrect = true,
    this.enableSuggestions = true,
    super.key,
  }) : assert(
         suffix == null || suffixIcon == null,
         'Pass either suffix or suffixIcon, not both.',
       );

  final String label;
  final TextEditingController? controller;
  final String? hint;
  final String? helper;

  /// When set, the field renders its error state. REQ-A11Y-006: the message is
  /// text, so the failure is never carried by the red outline alone.
  final String? errorText;
  final IconData? prefixIcon;

  /// A decorative trailing icon.
  final IconData? suffixIcon;

  /// An interactive trailing control, used instead of [suffixIcon]. It must be
  /// accessible on its own: an `AppIconButton` keeps the 48 dp target and
  /// carries a label.
  final Widget? suffix;
  final int? maxLength;
  final bool obscureText;
  final TextInputType? keyboardType;
  final ValueChanged<String>? onChanged;

  /// Lets autofill and password managers fill the field, for example
  /// `AutofillHints.email`. Related fields share an `AutofillGroup`.
  final Iterable<String>? autofillHints;

  /// The keyboard's action button. `TextInputAction.next` moves focus on to
  /// the next field.
  final TextInputAction? textInputAction;

  /// Called when the keyboard's action button is pressed.
  final ValueChanged<String>? onSubmitted;

  /// Both off for credentials: nothing typed is corrected or learned.
  final bool autocorrect;
  final bool enableSuggestions;

  @override
  Widget build(BuildContext context) {
    final colors = AppColors.of(context);
    final hasError = errorText != null;

    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        Text(
          label,
          style: AppTypography.labelMedium.copyWith(color: colors.onSurface),
        ),
        const SizedBox(height: AppSpacing.xxs),
        TextField(
          controller: controller,
          obscureText: obscureText,
          keyboardType: keyboardType,
          maxLength: maxLength,
          onChanged: onChanged,
          autofillHints: autofillHints,
          textInputAction: textInputAction,
          onSubmitted: onSubmitted,
          autocorrect: autocorrect,
          enableSuggestions: enableSuggestions,
          style: AppTypography.bodyMedium.copyWith(color: colors.onSurface),
          decoration: InputDecoration(
            hintText: hint,
            hintStyle: AppTypography.bodyMedium.copyWith(
              color: colors.onSurfaceVariant.withValues(
                alpha: AppOpacity.muted,
              ),
            ),
            helperText: helper,
            helperStyle: AppTypography.labelSmall.copyWith(
              color: colors.onSurfaceVariant,
            ),
            errorText: errorText,
            errorStyle: AppTypography.labelSmall.copyWith(color: colors.error),
            prefixIcon: prefixIcon == null
                ? null
                : Icon(prefixIcon, size: AppIconSize.md),
            // An interactive suffix is laid out at its own size: given the
            // field's width, a button that fills its space would take the
            // whole row from the text.
            suffixIcon: suffix != null
                ? UnconstrainedBox(child: suffix)
                : suffixIcon == null
                ? null
                : Icon(suffixIcon, size: AppIconSize.md),
            filled: true,
            fillColor: colors.surfaceVariant,
            contentPadding: const EdgeInsets.symmetric(
              horizontal: AppSpacing.md,
              vertical: AppSpacing.sm,
            ),
            border: OutlineInputBorder(
              borderRadius: BorderRadius.circular(AppRadius.md),
              borderSide: BorderSide(color: colors.outline),
            ),
            enabledBorder: OutlineInputBorder(
              borderRadius: BorderRadius.circular(AppRadius.md),
              borderSide: BorderSide(
                color: hasError ? colors.error : colors.outline,
              ),
            ),
            focusedBorder: OutlineInputBorder(
              borderRadius: BorderRadius.circular(AppRadius.md),
              borderSide: BorderSide(
                color: hasError ? colors.error : colors.primary,
                width: 2,
              ),
            ),
          ),
        ),
      ],
    );
  }
}
