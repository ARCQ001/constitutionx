/// The signed-in user's profile — REQ-FE-001, REQ-FE-003, REQ-FE-010,
/// REQ-CACHE-010; ADR 0011 (K1).
///
/// The `Notifier` layer for the Profile screen. It reads the profile through
/// the account repository that Authentication owns (REQ-MOD-002: across
/// modules only through the owner's repository interface) and holds it as a
/// [ViewState]. It is user-scoped: every way a session ends resets it, so one
/// user's profile is never shown to the next.
///
/// A profile saved by the edit screen replaces what is held ([replace]), so
/// the Profile screen shows the server's answer without asking again.
library;

import 'package:dio/dio.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../../core/errors/app_error.dart';
import '../../../shared/models/view_state.dart';
import '../../auth/application/account_providers.dart';
import '../../auth/domain/account.dart';
import '../../auth/domain/account_repository.dart';

typedef ProfileState = ViewState<UserProfile>;

final profileControllerProvider =
    NotifierProvider<ProfileController, ProfileState>(ProfileController.new);

class ProfileController extends Notifier<ProfileState> {
  CancelToken? _inFlight;

  @override
  ProfileState build() {
    ref.onDispose(() => _inFlight?.cancel());
    return const ViewState.initial();
  }

  /// Reads the profile from the server.
  Future<void> load() async {
    _inFlight?.cancel();
    final token = _inFlight = CancelToken();
    state = const ViewState.loading();
    try {
      final profile = await ref
          .read(accountRepositoryProvider)
          .fetchProfile(cancelToken: token);
      if (!_isCurrent(token)) return;
      state = ViewState.success(profile);
    } on AccountRequestCancelled {
      // Disposed or superseded: there is no one to tell.
    } on AppError catch (error) {
      if (!_isCurrent(token)) return;
      state = ViewState.error(
        message: error.message,
        retryable: error.isRetryable,
      );
    }
  }

  /// Holds [profile], the server's answer to a saved change.
  void replace(UserProfile profile) {
    _inFlight?.cancel();
    state = ViewState.success(profile);
  }

  bool _isCurrent(CancelToken token) => ref.mounted && !token.isCancelled;
}
