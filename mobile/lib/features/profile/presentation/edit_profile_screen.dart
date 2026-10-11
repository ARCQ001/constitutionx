/// The edit-profile screen — REQ-FE-003, REQ-FE-004, REQ-ERR-003,
/// REQ-A11Y-003, REQ-A11Y-005; ADR 0011 (K1); Stage 8 decision S8-D3.
///
/// The display name and the time zone, starting from the profile the Profile
/// screen holds. An emptied name clears it; the time zone is chosen from the
/// offsets in use around the world, or set to this device's own. "Save" is
/// enabled only once something differs, so an empty update is never sent, and
/// a saved profile returns to Profile with a confirmation.
///
/// Opened without a loaded profile (a deep link), the screen says so and
/// offers the way back, rather than editing a profile it has not read.
library;

import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';

import '../../../core/theme/app_colors.dart';
import '../../../core/theme/app_spacing.dart';
import '../../../core/theme/app_typography.dart';
import '../../../shared/components/app_button.dart';
import '../../../shared/components/app_card.dart';
import '../../../shared/components/app_error_state.dart';
import '../../../shared/components/app_list_tile.dart';
import '../../../shared/components/app_overlays.dart';
import '../../../shared/components/app_text_field.dart';
import '../../../shared/models/view_state.dart';
import '../../auth/domain/account.dart';
import '../application/edit_profile_controller.dart';
import '../application/profile_controller.dart';

class EditProfileScreen extends ConsumerWidget {
  const EditProfileScreen({super.key, this.deviceOffset});

  /// This device's offset from UTC; [DateTime.now] when null (tests fix it).
  final Duration? deviceOffset;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final profile = switch (ref.watch(profileControllerProvider)) {
      ViewSuccess<UserProfile>(:final data) => data,
      _ => null,
    };
    return Scaffold(
      appBar: AppBar(title: const Text('Edit profile')),
      body: SafeArea(
        child: profile == null
            ? AppErrorState(
                title: 'Profile not loaded',
                message: 'Open your profile first, then edit it.',
                onRetry: () => context.pop(),
                retryLabel: 'Back to Profile',
                retryIcon: Icons.arrow_back,
              )
            : _EditForm(
                profile: profile,
                deviceOffset: deviceOffset ?? DateTime.now().timeZoneOffset,
              ),
      ),
    );
  }
}

class _EditForm extends ConsumerStatefulWidget {
  const _EditForm({required this.profile, required this.deviceOffset});

  final UserProfile profile;
  final Duration deviceOffset;

  @override
  ConsumerState<_EditForm> createState() => _EditFormState();
}

class _EditFormState extends ConsumerState<_EditForm> {
  late final _name = TextEditingController(
    text: widget.profile.displayName ?? '',
  );
  late int _offset = widget.profile.timezoneOffsetMinutes;

  @override
  void initState() {
    super.initState();
    _name.addListener(_changed);
  }

  @override
  void dispose() {
    _name.dispose();
    super.dispose();
  }

  void _changed() => setState(() {});

  bool get _dirty => !profileUpdateFor(
    widget.profile,
    displayName: _name.text,
    timezoneOffsetMinutes: _offset,
  ).isEmpty;

  int get _deviceMinutes => clampTimezoneOffset(widget.deviceOffset.inMinutes);

  Future<void> _chooseOffset() async {
    final offsets = {...commonTimezoneOffsets, _offset}.toList()..sort();
    final chosen = await AppBottomSheet.show<int>(
      context,
      semanticLabel: 'Choose a time zone',
      builder: (sheetContext) => ListView(
        shrinkWrap: true,
        children: [
          for (final offset in offsets)
            AppListTile(
              title: utcOffsetLabel(offset),
              trailing: offset == _offset ? const Icon(Icons.check) : null,
              semanticLabel: offset == _offset
                  ? '${utcOffsetLabel(offset)}, selected'
                  : utcOffsetLabel(offset),
              onTap: () => Navigator.of(sheetContext).pop(offset),
            ),
        ],
      ),
    );
    if (chosen != null && mounted) setState(() => _offset = chosen);
  }

  Future<void> _save() async {
    await ref
        .read(editProfileControllerProvider.notifier)
        .save(
          widget.profile,
          displayName: _name.text,
          timezoneOffsetMinutes: _offset,
        );
    if (!mounted) return;
    if (ref.read(editProfileControllerProvider).request
        case ViewSuccess<void>()) {
      AppSnackbar.show(
        context,
        message: 'Profile saved.',
        tone: AppSnackbarTone.success,
      );
      context.pop();
    }
  }

  @override
  Widget build(BuildContext context) {
    final form = ref.watch(editProfileControllerProvider);
    final (busy, failure) = switch (form.request) {
      ViewInitial<void>() || ViewEmpty<void>() => (false, null),
      ViewLoading<void>() || ViewSuccess<void>() => (true, null),
      ViewError<void>(:final message) => (false, message),
    };
    final colors = AppColors.of(context);
    final device = _deviceMinutes;
    return ListView(
      padding: const EdgeInsets.all(AppSpacing.lg),
      children: [
        AppTextField(
          label: 'Display name',
          controller: _name,
          autofillHints: const [AutofillHints.name],
          textInputAction: TextInputAction.done,
          helper: 'Leave empty to remove it.',
          errorText: form.displayNameProblem?.message,
        ),
        const SizedBox(height: AppSpacing.lg),
        AppCard(
          padding: EdgeInsets.zero,
          child: AppListTile(
            title: 'Time zone',
            subtitle: utcOffsetLabel(_offset),
            trailing: const Icon(Icons.expand_more),
            semanticLabel:
                'Time zone, ${utcOffsetLabel(_offset)}. Double tap to change.',
            onTap: busy ? null : _chooseOffset,
          ),
        ),
        if (device != _offset) ...[
          const SizedBox(height: AppSpacing.xs),
          AppButton(
            label: "Use this device's time zone (${utcOffsetLabel(device)})",
            variant: AppButtonVariant.tertiary,
            onPressed: busy ? null : () => setState(() => _offset = device),
            isFullWidth: true,
          ),
        ],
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
          label: 'Save',
          onPressed: _dirty && !busy ? _save : null,
          isLoading: busy,
          isFullWidth: true,
        ),
      ],
    );
  }
}
