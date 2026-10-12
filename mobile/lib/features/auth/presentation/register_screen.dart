/// The registration screen — REQ-FE-003, REQ-FE-004, REQ-FE-010, REQ-ERR-003,
/// REQ-A11Y-003, REQ-A11Y-005, REQ-A11Y-006; ADR 0011 (K1, K3, B9).
///
/// Email, display name (optional), password and its confirmation, then
/// "Create account": the reading order is the focus order. The fields share an
/// autofill group, so a password manager can offer and save a new password,
/// and none feeds keyboard learning. Each field's problem shows under it.
///
/// A failure's catalog message is announced in a live region. An email that is
/// already registered is the server's answer (K3), shown as it says it. Once
/// the account exists but signing in to it failed, the only next step offered
/// is "Go to sign in". Nothing here navigates on success: once signed in, the
/// redirect guard moves on (REQ-FE-009).
library;

import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';

import '../../../core/routing/app_router.dart';
import '../../../core/theme/app_colors.dart';
import '../../../core/theme/app_spacing.dart';
import '../../../core/theme/app_typography.dart';
import '../../../shared/components/app_button.dart';
import '../../../shared/components/app_text_field.dart';
import '../../../shared/models/view_state.dart';
import '../application/register_controller.dart';
import 'account_switch_guard.dart';

class RegisterScreen extends ConsumerStatefulWidget {
  const RegisterScreen({super.key});

  @override
  ConsumerState<RegisterScreen> createState() => _RegisterScreenState();
}

class _RegisterScreenState extends ConsumerState<RegisterScreen> {
  final _email = TextEditingController();
  final _displayName = TextEditingController();
  final _password = TextEditingController();
  final _confirmation = TextEditingController();
  var _obscured = true;

  @override
  void dispose() {
    _email.dispose();
    _displayName.dispose();
    _password.dispose();
    _confirmation.dispose();
    super.dispose();
  }

  void _submit() {
    ref
        .read(registerControllerProvider.notifier)
        .submit(
          email: _email.text,
          password: _password.text,
          confirmation: _confirmation.text,
          displayName: _displayName.text,
        );
  }

  void _goToSignIn() => context.go(AppRoutes.signIn);

  @override
  Widget build(BuildContext context) {
    final form = ref.watch(registerControllerProvider);
    final (busy, failure) = switch (form.request) {
      ViewInitial<void>() || ViewEmpty<void>() => (false, null),
      ViewLoading<void>() || ViewSuccess<void>() => (true, null),
      ViewError<void>(:final message) => (false, message),
    };
    final created = form.accountCreated;
    // One toggle, on the first password field, shows or hides both.
    final toggle = AppIconButton(
      icon: _obscured
          ? Icons.visibility_outlined
          : Icons.visibility_off_outlined,
      semanticLabel: _obscured ? 'Show passwords' : 'Hide passwords',
      onPressed: () => setState(() => _obscured = !_obscured),
    );
    return AccountSwitchGuard(
      child: Scaffold(
        appBar: AppBar(title: const Text('Create account')),
        body: SafeArea(
          child: Center(
            child: SingleChildScrollView(
              padding: const EdgeInsets.all(AppSpacing.lg),
              child: AutofillGroup(
                child: Column(
                  mainAxisSize: MainAxisSize.min,
                  crossAxisAlignment: CrossAxisAlignment.stretch,
                  children: [
                    AppTextField(
                      label: 'Email',
                      controller: _email,
                      keyboardType: TextInputType.emailAddress,
                      autofillHints: const [AutofillHints.email],
                      textInputAction: TextInputAction.next,
                      autocorrect: false,
                      enableSuggestions: false,
                      errorText: form.emailProblem?.message,
                    ),
                    const SizedBox(height: AppSpacing.md),
                    AppTextField(
                      label: 'Display name (optional)',
                      controller: _displayName,
                      autofillHints: const [AutofillHints.name],
                      textInputAction: TextInputAction.next,
                      helper: 'Shown in the app. You can change it later.',
                      errorText: form.displayNameProblem?.message,
                    ),
                    const SizedBox(height: AppSpacing.md),
                    AppTextField(
                      label: 'Password',
                      controller: _password,
                      obscureText: _obscured,
                      autofillHints: const [AutofillHints.newPassword],
                      textInputAction: TextInputAction.next,
                      autocorrect: false,
                      enableSuggestions: false,
                      helper: 'At least 12 characters.',
                      errorText: form.passwordProblem?.message,
                      suffix: toggle,
                    ),
                    const SizedBox(height: AppSpacing.md),
                    AppTextField(
                      label: 'Confirm password',
                      controller: _confirmation,
                      obscureText: _obscured,
                      autofillHints: const [AutofillHints.newPassword],
                      textInputAction: TextInputAction.done,
                      onSubmitted: (_) => _submit(),
                      autocorrect: false,
                      enableSuggestions: false,
                      errorText: form.confirmationProblem?.message,
                    ),
                    if (created) ...[
                      const SizedBox(height: AppSpacing.md),
                      const _Notice(
                        'Your account was created. Sign in to continue.',
                        isError: false,
                      ),
                    ],
                    if (failure != null) ...[
                      const SizedBox(height: AppSpacing.md),
                      _Notice(failure, isError: true),
                    ],
                    const SizedBox(height: AppSpacing.lg),
                    if (created)
                      AppButton(
                        label: 'Go to sign in',
                        icon: Icons.login,
                        onPressed: _goToSignIn,
                        isFullWidth: true,
                      )
                    else ...[
                      AppButton(
                        label: 'Create account',
                        onPressed: _submit,
                        isLoading: busy,
                        isFullWidth: true,
                      ),
                      const SizedBox(height: AppSpacing.xs),
                      AppButton(
                        label: 'I already have an account',
                        variant: AppButtonVariant.tertiary,
                        onPressed: busy ? null : _goToSignIn,
                        isFullWidth: true,
                      ),
                    ],
                  ],
                ),
              ),
            ),
          ),
        ),
      ),
    );
  }
}

/// A message announced when it appears, marked by an icon as well as colour
/// (REQ-A11Y-006).
class _Notice extends StatelessWidget {
  const _Notice(this.message, {required this.isError});

  final String message;
  final bool isError;

  @override
  Widget build(BuildContext context) {
    final colors = AppColors.of(context);
    final color = isError ? colors.error : colors.onSurface;
    return Semantics(
      liveRegion: true,
      container: true,
      child: Row(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Icon(
            isError ? Icons.error_outline : Icons.check_circle_outline,
            size: AppIconSize.md,
            color: isError ? colors.error : colors.primary,
          ),
          const SizedBox(width: AppSpacing.xs),
          Expanded(
            child: Text(
              message,
              style: AppTypography.bodyMedium.copyWith(color: color),
            ),
          ),
        ],
      ),
    );
  }
}
