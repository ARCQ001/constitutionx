/// The Profile screen — REQ-FE-003, REQ-FE-004, REQ-UIX-002, REQ-ACC-002;
/// ADR 0011 (K1, D14); ADR 0007 (D13).
///
/// The signed-in account as the server holds it: display name, email, time
/// zone and the date the account was created — never an identifier, hash or
/// status. Three actions: "Edit profile", "Sign out" (after a confirmation,
/// as from Articles), and "Delete account", which opens the deletion screen in
/// one tap, so the request itself is two taps from Profile (REQ-ACC-002).
///
/// The four states: Initial renders nothing and starts the load after the
/// first frame; Loading is a skeleton in the final layout; a retryable failure
/// offers "Try again"; one that cannot be retried means the session has
/// ended, so it offers "Sign in" (D13).
library;

import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';

import '../../../core/cache/local_user_data.dart';
import '../../../core/errors/app_error.dart';
import '../../../core/routing/app_router.dart';
import '../../../core/security/session_owner.dart';
import '../../../core/theme/app_colors.dart';
import '../../../core/theme/app_spacing.dart';
import '../../../shared/components/app_button.dart';
import '../../../shared/components/app_card.dart';
import '../../../shared/components/app_error_state.dart';
import '../../../shared/components/app_navigation.dart';
import '../../../shared/components/app_overlays.dart';
import '../../../shared/components/app_section_header.dart';
import '../data/account_export.dart';
import '../../../shared/components/app_skeleton.dart';
import '../../../shared/formatting/dates.dart';
import '../../../shared/models/view_state.dart';
import '../../auth/application/auth_controller.dart';
import '../../auth/domain/account.dart';
import '../application/profile_controller.dart';
import '../../settings/presentation/server_address_tile.dart';

class ProfileScreen extends ConsumerStatefulWidget {
  const ProfileScreen({super.key});

  @override
  ConsumerState<ProfileScreen> createState() => _ProfileScreenState();
}

class _ProfileScreenState extends ConsumerState<ProfileScreen> {
  var _signingOut = false;
  var _exporting = false;

  Future<void> _export() async {
    setState(() => _exporting = true);
    String message;
    try {
      final where = await ref.read(accountExporterProvider).export();
      message = 'Your data was saved to $where.';
    } on AppError catch (error) {
      message = error.code == AppErrorCode.rateLimited
          ? 'You can download your data once a day. Please try again tomorrow.'
          : error.message;
    }
    if (!mounted) return;
    setState(() => _exporting = false);
    ScaffoldMessenger.of(
      context,
    ).showSnackBar(SnackBar(content: Text(message)));
  }

  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (!mounted) return;
      if (ref.read(profileControllerProvider) is ViewInitial<UserProfile>) {
        _load();
      }
    });
  }

  void _load() => ref.read(profileControllerProvider.notifier).load();

  Future<void> _signOut() async {
    // Read now, so the warning reflects what would be discarded at this
    // moment (REQ-CACHE-007, REQ-CACHE-010).
    final unsynced = await unsyncedNow(
      ref.read(localUserDataProvider),
      ref.read(sessionOwnerProvider)(),
    );
    if (!mounted) return;
    final confirmed = await AppDialog.show(
      context,
      title: 'Sign out?',
      message: signOutMessage(unsynced),
      confirmLabel: 'Sign out',
      cancelLabel: 'Cancel',
    );
    if (confirmed != true || !mounted) return;
    setState(() => _signingOut = true);
    try {
      await ref.read(authControllerProvider.notifier).signOut();
    } finally {
      if (mounted) setState(() => _signingOut = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final state = ref.watch(profileControllerProvider);
    return Scaffold(
      appBar: AppBar(title: const Text('Profile')),
      body: SafeArea(
        child: switch (state) {
          ViewInitial<UserProfile>() => const SizedBox.shrink(),
          ViewLoading<UserProfile>() => const _ProfileSkeleton(),
          ViewSuccess<UserProfile>(:final data) => _ProfileBody(
            profile: data,
            signingOut: _signingOut,
            exporting: _exporting,
            onExport: _export,
            onEdit: () => context.push(AppRoutes.editProfile),
            onSignOut: _signOut,
            onDelete: () => context.push(AppRoutes.deleteAccount),
          ),
          // A signed-in user always has a profile: there is no Empty.
          ViewEmpty<UserProfile>() => const SizedBox.shrink(),
          ViewError<UserProfile>(:final message, retryable: true) =>
            AppErrorState(message: message, onRetry: _load),
          ViewError<UserProfile>(:final message) => AppErrorState(
            message: message,
            onRetry: () =>
                ref.read(authControllerProvider.notifier).endSession(),
            retryLabel: 'Sign in',
            retryIcon: Icons.login,
          ),
        },
      ),
    );
  }
}

class _ProfileBody extends StatelessWidget {
  const _ProfileBody({
    required this.profile,
    required this.signingOut,
    required this.exporting,
    required this.onExport,
    required this.onEdit,
    required this.onSignOut,
    required this.onDelete,
  });

  final UserProfile profile;
  final bool signingOut;
  final bool exporting;
  final VoidCallback onExport;
  final VoidCallback onEdit;
  final VoidCallback onSignOut;
  final VoidCallback onDelete;

  @override
  Widget build(BuildContext context) {
    final colors = AppColors.of(context);
    final textTheme = Theme.of(context).textTheme;
    final name = profile.displayName;
    return ListView(
      padding: const EdgeInsets.all(AppSpacing.md),
      children: [
        AppCard(
          child: Row(
            children: [
              // Decorative here: the name and email beside it are read out.
              ExcludeSemantics(
                child: AppAvatar(displayName: name ?? profile.email),
              ),
              const SizedBox(width: AppSpacing.md),
              Expanded(
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Semantics(
                      header: true,
                      child: Text(
                        name ?? 'No display name',
                        style: textTheme.titleLarge?.copyWith(
                          color: name == null ? colors.onSurfaceVariant : null,
                        ),
                      ),
                    ),
                    const SizedBox(height: AppSpacing.xxs),
                    Text(
                      profile.email,
                      style: textTheme.bodyMedium?.copyWith(
                        color: colors.onSurfaceVariant,
                      ),
                    ),
                  ],
                ),
              ),
            ],
          ),
        ),
        const SizedBox(height: AppSpacing.lg),
        const AppSectionHeader(title: 'Account'),
        const SizedBox(height: AppSpacing.xs),
        _Detail(
          label: 'Time zone',
          value: utcOffsetLabel(profile.timezoneOffsetMinutes),
        ),
        _Detail(label: 'Member since', value: humanDate(profile.createdAt)),
        const SizedBox(height: AppSpacing.lg),
        AppButton(
          label: 'Edit profile',
          icon: Icons.edit_outlined,
          variant: AppButtonVariant.secondary,
          onPressed: onEdit,
          isFullWidth: true,
        ),
        const SizedBox(height: AppSpacing.xs),
        AppButton(
          label: 'Download my data',
          icon: Icons.download_outlined,
          variant: AppButtonVariant.secondary,
          onPressed: exporting ? null : onExport,
          isLoading: exporting,
          isFullWidth: true,
        ),
        const SizedBox(height: AppSpacing.xs),
        const ServerAddressTile(),
        const SizedBox(height: AppSpacing.xs),
        AppButton(
          label: 'Sign out',
          icon: Icons.logout,
          variant: AppButtonVariant.secondary,
          onPressed: signingOut ? null : onSignOut,
          isLoading: signingOut,
          isFullWidth: true,
        ),
        const SizedBox(height: AppSpacing.xl),
        AppButton(
          label: 'Delete account',
          icon: Icons.delete_outline,
          variant: AppButtonVariant.destructive,
          onPressed: signingOut ? null : onDelete,
          isFullWidth: true,
        ),
      ],
    );
  }
}

/// One labelled value, read as "Time zone, UTC+05:30" (REQ-A11Y-008).
class _Detail extends StatelessWidget {
  const _Detail({required this.label, required this.value});

  final String label;
  final String value;

  @override
  Widget build(BuildContext context) {
    final colors = AppColors.of(context);
    final textTheme = Theme.of(context).textTheme;
    return MergeSemantics(
      child: Padding(
        padding: const EdgeInsets.symmetric(vertical: AppSpacing.xs),
        child: Wrap(
          spacing: AppSpacing.sm,
          runSpacing: AppSpacing.xxs,
          children: [
            Text(
              label,
              style: textTheme.bodyMedium?.copyWith(
                color: colors.onSurfaceVariant,
              ),
            ),
            Text(value, style: textTheme.bodyLarge),
          ],
        ),
      ),
    );
  }
}

class _ProfileSkeleton extends StatelessWidget {
  const _ProfileSkeleton();

  @override
  Widget build(BuildContext context) {
    return Semantics(
      label: 'Loading profile',
      child: ExcludeSemantics(
        child: ListView(
          padding: const EdgeInsets.all(AppSpacing.md),
          children: const [
            AppSkeleton(height: 88, radius: AppRadius.md),
            SizedBox(height: AppSpacing.lg),
            AppSkeleton(height: 20, width: 120),
            SizedBox(height: AppSpacing.sm),
            AppSkeleton(height: 18, width: 220),
            SizedBox(height: AppSpacing.sm),
            AppSkeleton(height: 18, width: 200),
          ],
        ),
      ),
    );
  }
}
