/// The edit-profile form's state — REQ-FE-001, REQ-FE-003, REQ-FE-010; ADR
/// 0011 (K1); Stage 8 decision S8-D3.
///
/// The form changes the display name and the time-zone offset. Only what
/// differs from the stored profile is sent: a name emptied is sent as
/// `null` (cleared), a name or offset left as it was is not sent at all, and
/// with nothing changed nothing is sent. The server's answer replaces the
/// profile the Profile screen holds.
///
/// `Initial` is the idle form, `Loading` a save in flight, `Success` saved,
/// `Error` a catalog message. The provider is disposed with its screen, which
/// cancels the save in flight (REQ-FE-010).
library;

import 'package:dio/dio.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../../core/errors/app_error.dart';
import '../../../shared/models/view_state.dart';
import '../../auth/application/account_providers.dart';
import '../../auth/domain/account.dart';
import '../../auth/domain/account_repository.dart';
import 'profile_controller.dart';

typedef EditProfileForm = ({
  ViewState<void> request,
  AccountProblem? displayNameProblem,
});

const EditProfileForm _idle = (
  request: ViewState<void>.initial(),
  displayNameProblem: null,
);

final editProfileControllerProvider =
    NotifierProvider.autoDispose<EditProfileController, EditProfileForm>(
      EditProfileController.new,
    );

/// The update that turns [original] into the typed [displayName] and the
/// chosen [timezoneOffsetMinutes]; empty when nothing differs.
ProfileUpdate profileUpdateFor(
  UserProfile original, {
  required String displayName,
  required int timezoneOffsetMinutes,
}) {
  final name = displayName.trim();
  final DisplayNameChange? nameChange;
  if (name.isEmpty) {
    nameChange = original.displayName == null
        ? null
        : const DisplayNameChange.clear();
  } else {
    nameChange = name == original.displayName
        ? null
        : DisplayNameChange.set(name);
  }
  return ProfileUpdate(
    displayName: nameChange,
    timezoneOffsetMinutes:
        timezoneOffsetMinutes == original.timezoneOffsetMinutes
        ? null
        : timezoneOffsetMinutes,
  );
}

class EditProfileController extends Notifier<EditProfileForm> {
  CancelToken? _inFlight;

  @override
  EditProfileForm build() {
    ref.onDispose(() => _inFlight?.cancel());
    return _idle;
  }

  /// Saves what differs from [original]. Ignored while a save is in flight or
  /// has succeeded, and when nothing differs.
  Future<void> save(
    UserProfile original, {
    required String displayName,
    required int timezoneOffsetMinutes,
  }) async {
    if (state.request case ViewLoading<void>() || ViewSuccess<void>()) return;
    final problem = displayNameProblemOf(
      displayName.trim().isEmpty ? null : displayName.trim(),
    );
    if (problem != null) {
      state = (request: const ViewState.initial(), displayNameProblem: problem);
      return;
    }
    final update = profileUpdateFor(
      original,
      displayName: displayName,
      timezoneOffsetMinutes: clampTimezoneOffset(timezoneOffsetMinutes),
    );
    if (update.isEmpty) return;
    state = (request: const ViewState.loading(), displayNameProblem: null);
    final token = _inFlight = CancelToken();
    try {
      final saved = await ref
          .read(accountRepositoryProvider)
          .updateProfile(update, cancelToken: token);
      if (!ref.mounted) return;
      ref.read(profileControllerProvider.notifier).replace(saved);
      state = (
        request: const ViewState.success(null),
        displayNameProblem: null,
      );
    } on AccountRequestCancelled {
      // The screen went away: nobody is waiting (REQ-FE-010).
    } on AppError catch (error) {
      if (!ref.mounted) return;
      state = (
        request: ViewState.error(
          message: error.message,
          retryable: error.isRetryable,
        ),
        displayNameProblem: null,
      );
    }
  }
}
