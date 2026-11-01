/// The sign-in screen — REQ-FE-003, REQ-FE-004, REQ-FE-010, REQ-ERR-003,
/// REQ-A11Y-003, REQ-A11Y-005, REQ-A11Y-006; ADR 0011 (Mobile, B1); Stage 10
/// decisions S10-D6, S10-D9 and S10-D10.
///
/// Email, then the password with its show/hide toggle, then "Sign in": the
/// reading order is the focus order. The fields share an autofill group, so a
/// password manager can fill and save them, and neither feeds keyboard
/// learning.
///
/// A failure shows its catalog message in a live region, so it is announced.
/// A retryable one leaves the form ready to send again. One that is not (a
/// disabled account, or one being deleted) also offers "Use a different
/// account", the only next step there is. An account whose deletion is pending
/// is told what restoring it means and offered "Restore my account", which asks
/// for confirmation and then uses the credentials still in the fields — never
/// stored or passed anywhere else (§47.1). "Create an account" opens
/// registration. Nothing here navigates on success: once signed in, the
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
import '../../../shared/components/app_overlays.dart';
import '../../../shared/components/app_text_field.dart';
import '../../../shared/models/view_state.dart';
import '../application/sign_in_controller.dart';
import 'account_switch_guard.dart';
import '../../settings/presentation/server_address_tile.dart';

class SignInScreen extends ConsumerStatefulWidget {
  const SignInScreen({super.key});

  @override
  ConsumerState<SignInScreen> createState() => _SignInScreenState();
}

class _SignInScreenState extends ConsumerState<SignInScreen> {
  final _email = TextEditingController();
  final _password = TextEditingController();
  var _obscured = true;

  @override
  void dispose() {
    _email.dispose();
    _password.dispose();
    super.dispose();
  }

  void _submit() {
    ref
        .read(signInControllerProvider.notifier)
        .submit(email: _email.text, password: _password.text);
  }

  void _useDifferentAccount() {
    _email.clear();
    _password.clear();
    ref.read(signInControllerProvider.notifier).reset();
    // Back to the first field in the focus order: email.
    FocusTraversalGroup.of(context)
        .findFirstFocus(FocusScope.of(context), ignoreCurrentFocus: true)
        ?.requestFocus();
  }

  /// Confirms, then restores the pending-deletion account with what is typed.
  Future<void> _restore() async {
    final confirmed = await AppDialog.show(
      context,
      title: 'Restore your account?',
      message:
          'This cancels your deletion request. Your account and everything '
          "kept for it stay, and you'll be signed in.",
      confirmLabel: 'Restore',
      cancelLabel: 'Cancel',
    );
    if (confirmed != true || !mounted) return;
    await ref
        .read(signInControllerProvider.notifier)
        .restore(email: _email.text, password: _password.text);
  }

  /// To registration; its "I already have an account" comes back here.
  void _createAccount() => context.go(AppRoutes.register);

  @override
  Widget build(BuildContext context) {
    final form = ref.watch(signInControllerProvider);
    // Exhaustive over the union (REQ-FE-004); `Empty` is the idle form.
    final (busy, failure) = switch (form.request) {
      ViewInitial<void>() || ViewEmpty<void>() => (false, null),
      ViewLoading<void>() || ViewSuccess<void>() => (true, null),
      ViewError<void>(:final message, :final retryable) => (
        false,
        (message: message, retryable: retryable),
      ),
    };
    return AccountSwitchGuard(
      child: Scaffold(
        appBar: AppBar(title: const Text('Sign in')),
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
                      label: 'Password',
                      controller: _password,
                      obscureText: _obscured,
                      autofillHints: const [AutofillHints.password],
                      textInputAction: TextInputAction.done,
                      onSubmitted: (_) => _submit(),
                      autocorrect: false,
                      enableSuggestions: false,
                      errorText: form.passwordProblem?.message,
                      suffix: AppIconButton(
                        icon: _obscured
                            ? Icons.visibility_outlined
                            : Icons.visibility_off_outlined,
                        semanticLabel: _obscured
                            ? 'Show password'
                            : 'Hide password',
                        onPressed: () => setState(() => _obscured = !_obscured),
                      ),
                    ),
                    if (failure != null) ...[
                      const SizedBox(height: AppSpacing.md),
                      _Failure(failure.message),
                    ],
                    if (form.restorable) ...[
                      const SizedBox(height: AppSpacing.sm),
                      Text(
                        'You asked to delete this account. Within 30 days of '
                        'that request you can restore it: the deletion is '
                        "cancelled and you're signed in.",
                        style: AppTypography.bodyMedium,
                      ),
                      const SizedBox(height: AppSpacing.md),
                      AppButton(
                        label: 'Restore my account',
                        icon: Icons.restore,
                        onPressed: busy ? null : _restore,
                        isLoading: busy,
                        isFullWidth: true,
                      ),
                    ],
                    const SizedBox(height: AppSpacing.lg),
                    AppButton(
                      label: 'Sign in',
                      variant: form.restorable
                          ? AppButtonVariant.secondary
                          : AppButtonVariant.primary,
                      onPressed: form.restorable && busy ? null : _submit,
                      isLoading: busy && !form.restorable,
                      isFullWidth: true,
                    ),
                    if (failure?.retryable == false) ...[
                      const SizedBox(height: AppSpacing.xs),
                      AppButton(
                        label: 'Use a different account',
                        variant: AppButtonVariant.secondary,
                        onPressed: _useDifferentAccount,
                        isFullWidth: true,
                      ),
                    ],
                    const SizedBox(height: AppSpacing.xs),
                    AppButton(
                      label: 'Create an account',
                      variant: AppButtonVariant.tertiary,
                      onPressed: busy ? null : _createAccount,
                      isFullWidth: true,
                    ),
                    const SizedBox(height: AppSpacing.lg),
                    const ServerAddressTile(),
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

/// A failure's message: announced when it appears, and marked by an icon as
/// well as colour (REQ-A11Y-006).
class _Failure extends StatelessWidget {
  const _Failure(this.message);

  final String message;

  @override
  Widget build(BuildContext context) {
    final colors = AppColors.of(context);
    return Semantics(
      liveRegion: true,
      container: true,
      child: Row(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Icon(Icons.error_outline, size: AppIconSize.md, color: colors.error),
          const SizedBox(width: AppSpacing.xs),
          Expanded(
            child: Text(
              message,
              style: AppTypography.bodyMedium.copyWith(color: colors.error),
            ),
          ),
        ],
      ),
    );
  }
}
