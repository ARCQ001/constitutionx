/// The account-deletion screen — section 47.1 (REQ-ACC-002, REQ-ACC-004,
/// REQ-ACC-005); ADR 0011 (D6, D7, B14); REQ-CACHE-010.
///
/// Says plainly what deleting the account does before anything is sent: the
/// account stops working at once and every session ends, and after 30 days the
/// account and everything kept for it are permanently deleted. Constitutional
/// content is not personal data and is not affected (REQ-ACC-005). Until the
/// purge date the account can be restored by signing in again (§47.1; the
/// sign-in screen offers it), and the screen, the confirmation and the receipt
/// say so.
///
/// The password confirms the request (D6). "Delete my account" asks once more
/// in a dialog that names what is deleted; only "Delete" there sends the
/// request, and the screen cannot be left while it is in flight. On success
/// the receipt's purge date is shown; however the receipt closes — its button,
/// a tap outside it, or the screen going away — the session ends on this
/// device, after which the guard shows sign-in.
library;

import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../../core/theme/app_colors.dart';
import '../../../core/theme/app_spacing.dart';
import '../../../core/theme/app_typography.dart';
import '../../../shared/components/app_button.dart';
import '../../../shared/components/app_overlays.dart';
import '../../../shared/components/app_text_field.dart';
import '../../../shared/formatting/dates.dart';
import '../../../shared/models/view_state.dart';
import '../../auth/application/auth_controller.dart';
import '../../auth/domain/account.dart';
import '../application/delete_account_controller.dart';

/// What is permanently deleted with an account (REQ-ACC-004), in a reader's
/// words.
const deletedData = [
  'your profile and sign-in sessions',
  'your learning progress, XP and achievements',
  'your bookmarks and quiz attempts',
  'your scenario and role-play sessions',
  'your video progress and notification preferences',
];

class DeleteAccountScreen extends ConsumerStatefulWidget {
  const DeleteAccountScreen({super.key});

  @override
  ConsumerState<DeleteAccountScreen> createState() =>
      _DeleteAccountScreenState();
}

class _DeleteAccountScreenState extends ConsumerState<DeleteAccountScreen> {
  final _password = TextEditingController();
  var _obscured = true;

  @override
  void dispose() {
    _password.dispose();
    super.dispose();
  }

  Future<void> _delete() async {
    final controller = ref.read(deleteAccountControllerProvider.notifier);
    if (!controller.check(_password.text)) return;
    final confirmed = await AppDialog.show(
      context,
      title: 'Delete your account?',
      message:
          'Your account stops working now and is permanently deleted after '
          '30 days, with ${deletedData.join(', ')}. Until then you can '
          'restore it by signing in again.',
      confirmLabel: 'Delete',
      cancelLabel: 'Cancel',
      isDestructive: true,
    );
    if (confirmed != true || !mounted) return;
    // Global, so it still works if this screen goes away meanwhile.
    final auth = ref.read(authControllerProvider.notifier);
    await controller.submit(_password.text);
    if (!mounted) return;
    if (ref.read(deleteAccountControllerProvider).request
        case ViewSuccess<DeletionReceipt>(:final data)) {
      _password.clear();
      try {
        await AppDialog.show(
          context,
          title: 'Deletion requested',
          message:
              'Your account will be permanently deleted on '
              '${humanDate(data.purgeAfter)}. Until then, you can restore it '
              'by signing in again. You have been signed out.',
        );
      } finally {
        // The tokens are already gone; this resets every user's data too.
        await auth.endSession();
      }
    }
  }

  @override
  Widget build(BuildContext context) {
    final form = ref.watch(deleteAccountControllerProvider);
    // Once requested, the action stays disabled but stops spinning: the
    // receipt is what shows next.
    final (sending, requested, failure) = switch (form.request) {
      ViewInitial() || ViewEmpty() => (false, false, null),
      ViewLoading() => (true, false, null),
      ViewSuccess() => (false, true, null),
      ViewError(:final message) => (false, false, message),
    };
    final colors = AppColors.of(context);
    final textTheme = Theme.of(context).textTheme;
    // While the request is in flight its answer decides whether the account
    // exists, so the screen stays until it arrives.
    return PopScope(
      canPop: !sending,
      child: Scaffold(
        appBar: AppBar(title: const Text('Delete account')),
        body: SafeArea(
          child: ListView(
            padding: const EdgeInsets.all(AppSpacing.lg),
            children: [
              Semantics(
                header: true,
                child: Text(
                  'Deleting your account',
                  style: textTheme.titleLarge,
                ),
              ),
              const SizedBox(height: AppSpacing.sm),
              Text(
                'Your account stops working as soon as you confirm, and you are '
                'signed out everywhere. After 30 days it is permanently deleted, '
                'with:',
                style: textTheme.bodyLarge,
              ),
              const SizedBox(height: AppSpacing.xs),
              for (final item in deletedData)
                Padding(
                  padding: const EdgeInsets.only(
                    left: AppSpacing.sm,
                    bottom: AppSpacing.xxs,
                  ),
                  child: Text('• $item', style: textTheme.bodyLarge),
                ),
              const SizedBox(height: AppSpacing.sm),
              Text(
                'Until then you can restore your account by signing in again. '
                'Constitutional content, such as Articles and Learn modules, is '
                'not personal data and is not affected.',
                style: textTheme.bodyMedium?.copyWith(
                  color: colors.onSurfaceVariant,
                ),
              ),
              const SizedBox(height: AppSpacing.lg),
              AppTextField(
                label: 'Password',
                controller: _password,
                obscureText: _obscured,
                autofillHints: const [AutofillHints.password],
                textInputAction: TextInputAction.done,
                autocorrect: false,
                enableSuggestions: false,
                helper: 'Enter your password to confirm.',
                errorText: form.passwordProblem?.message,
                suffix: AppIconButton(
                  icon: _obscured
                      ? Icons.visibility_outlined
                      : Icons.visibility_off_outlined,
                  semanticLabel: _obscured ? 'Show password' : 'Hide password',
                  onPressed: () => setState(() => _obscured = !_obscured),
                ),
              ),
              if (failure != null) ...[
                const SizedBox(height: AppSpacing.md),
                Semantics(
                  liveRegion: true,
                  container: true,
                  child: Row(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Icon(
                        Icons.error_outline,
                        size: AppIconSize.md,
                        color: colors.error,
                      ),
                      const SizedBox(width: AppSpacing.xs),
                      Expanded(
                        child: Text(
                          failure,
                          style: AppTypography.bodyMedium.copyWith(
                            color: colors.error,
                          ),
                        ),
                      ),
                    ],
                  ),
                ),
              ],
              const SizedBox(height: AppSpacing.lg),
              AppButton(
                label: 'Delete my account',
                icon: Icons.delete_forever_outlined,
                variant: AppButtonVariant.destructive,
                onPressed: sending || requested ? null : _delete,
                isLoading: sending,
                isFullWidth: true,
              ),
            ],
          ),
        ),
      ),
    );
  }
}
