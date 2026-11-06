/// The account-deletion request — REQ-FE-001, REQ-FE-003, REQ-CACHE-010;
/// section 47.1 (REQ-ACC-002); ADR 0011 (D6, D7, K2).
///
/// The password is checked for presence here and for correctness by the
/// server (D6). A wrong password is the field's own problem, said plainly — the
/// catalog's sign-in wording mentions an email this form never asks for (ADR
/// 0011, residual K2 note). Every other failure is the catalog's message.
///
/// On success the server has already ended every session of the account (D7),
/// so this device's tokens are dropped at once, from memory and storage,
/// whatever then happens to the screen. The receipt is held so the screen can
/// say when the account will be purged; the screen then signs out fully (every
/// user-scoped provider reset, REQ-CACHE-010) however its dialog is closed. If
/// the controller is gone by the time the answer arrives, nobody can show the
/// receipt, so the full sign-out happens here and then.
///
/// The request is never cancelled once sent: its answer decides whether the
/// account still exists. A failure leaves the session exactly as it was.
library;

import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../../core/cache/local_user_data.dart';
import '../../../core/errors/app_error.dart';
import '../../../core/security/session_owner.dart';
import '../../../shared/models/view_state.dart';
import '../../auth/application/auth_controller.dart';
import '../../auth/application/account_providers.dart';
import '../../auth/domain/account.dart';

typedef DeleteAccountForm = ({
  ViewState<DeletionReceipt> request,
  AccountProblem? passwordProblem,
});

const DeleteAccountForm _idle = (
  request: ViewState<DeletionReceipt>.initial(),
  passwordProblem: null,
);

final deleteAccountControllerProvider =
    NotifierProvider.autoDispose<DeleteAccountController, DeleteAccountForm>(
      DeleteAccountController.new,
    );

class DeleteAccountController extends Notifier<DeleteAccountForm> {
  @override
  DeleteAccountForm build() => _idle;

  /// Whether [password] could be sent: something typed, within the limit.
  /// Sets the field's problem when not.
  bool check(String password) {
    final problem = switch (password.runes.length) {
      0 => AccountProblem.currentPasswordMissing,
      > 128 => AccountProblem.passwordTooLong,
      _ => null,
    };
    if (problem != null) {
      state = (request: const ViewState.initial(), passwordProblem: problem);
    }
    return problem == null;
  }

  /// Sends the deletion request. Ignored while one is in flight or after it
  /// succeeded. Only call after the user has confirmed it.
  Future<void> submit(String password) async {
    if (state.request case ViewLoading() || ViewSuccess()) return;
    if (!check(password)) return;
    state = (request: const ViewState.loading(), passwordProblem: null);
    // Read before the request: they must still work if this controller is
    // disposed while it is in flight.
    final repository = ref.read(accountRepositoryProvider);
    final dropTokens = ref.read(endSessionProvider);
    final auth = ref.read(authControllerProvider.notifier);
    final localData = ref.read(localUserDataProvider);
    final owner = ref.read(sessionOwnerProvider)();
    try {
      final receipt = await repository.requestDeletion(password);
      // The account's sessions are over on the server (D7): none stays here.
      // Dropped first, so no write for this owner can start after the purge.
      await dropTokens();
      // The account is going: nothing it queued on this device stays
      // (REQ-CACHE-010). A failed request never reaches here, so its pending
      // work and its session are kept.
      if (owner != null) {
        try {
          await localData.purge(owner);
        } on Exception {
          // Unwritable database: the rows stay owned and are never sent for
          // anyone else.
        }
      }
      if (!ref.mounted) {
        await auth.endSession(); // no screen left to show the receipt
        return;
      }
      state = (request: ViewState.success(receipt), passwordProblem: null);
    } on AppError catch (error) {
      if (!ref.mounted) return;
      state = error.code == AppErrorCode.invalidCredentials
          ? (
              request: const ViewState.initial(),
              passwordProblem: AccountProblem.currentPasswordWrong,
            )
          : (
              request: ViewState.error(
                message: error.message,
                retryable: error.isRetryable,
              ),
              passwordProblem: null,
            );
    }
  }
}
