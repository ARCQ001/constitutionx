/// The sign-in form's state — REQ-FE-001, REQ-FE-003, REQ-FE-010; ADR 0011
/// (Mobile); Stage 10 decision S10-D10.
///
/// The request is a [ViewState]: `Initial` is the idle form, `Loading` a
/// sign-in in flight, `Success` signed in (the guard then leaves this
/// screen), and `Error` a catalog message with whether resubmitting can help.
/// `Empty` is never used, because a form has no empty result (F13). Field
/// problems sit beside the request, one per field, and nothing is sent while
/// either exists.
///
/// An account whose deletion is pending answers a correct sign-in with
/// `accountDeletionPending`; within its 30-day window it can be restored
/// (§47.1), so the form marks itself [SignInForm.restorable] and [restore]
/// sends the same credentials, kept only in the screen's fields, to cancel the
/// deletion. Past the window the account stays pending, and the form says it
/// can no longer be restored.
///
/// The provider is disposed with its screen, and disposing it cancels the
/// sign-in or restoration in flight (REQ-FE-010).
library;

import 'package:dio/dio.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../../core/errors/app_error.dart';
import '../../../core/security/token_store.dart';
import '../../../shared/models/view_state.dart';
import '../domain/auth_repository.dart';
import '../domain/credentials.dart';
import 'auth_controller.dart';

typedef SignInForm = ({
  ViewState<void> request,
  CredentialProblem? emailProblem,
  CredentialProblem? passwordProblem,

  /// The account's deletion is pending, and restoring it may be offered.
  bool restorable,
});

const SignInForm _idle = (
  request: ViewState<void>.initial(),
  emailProblem: null,
  passwordProblem: null,
  restorable: false,
);

/// Said when restoring finds the account past its window (§47.1).
const restoreWindowClosedMessage =
    'This account can no longer be restored. It is scheduled for deletion.';

final signInControllerProvider =
    NotifierProvider.autoDispose<SignInController, SignInForm>(
      SignInController.new,
    );

class SignInController extends Notifier<SignInForm> {
  CancelToken? _inFlight;

  @override
  SignInForm build() {
    ref.onDispose(() => _inFlight?.cancel());
    return _idle;
  }

  /// Checks what was typed, then signs in with it. Ignored while a sign-in is
  /// in flight or has already succeeded.
  Future<void> submit({required String email, required String password}) async {
    if (state.request case ViewLoading<void>() || ViewSuccess<void>()) return;
    final credentials = Credentials(email: email, password: password);
    final emailProblem = credentials.emailProblem;
    final passwordProblem = credentials.passwordProblem;
    if (emailProblem != null || passwordProblem != null) {
      state = (
        request: const ViewState.initial(),
        emailProblem: emailProblem,
        passwordProblem: passwordProblem,
        restorable: false,
      );
      return;
    }
    state = _request(const ViewState.loading());
    final cancelToken = _inFlight = CancelToken();
    try {
      final update = await ref
          .read(authControllerProvider.notifier)
          .signIn(credentials, cancelToken: cancelToken);
      if (!ref.mounted) return;
      state = update == TokenUpdate.discarded
          ? _failed(const AppError(AppErrorCode.internal))
          : _request(const ViewState.success(null));
    } on AppError catch (error) {
      if (ref.mounted) state = _failed(error);
    } on SignInCancelled {
      // Cancelled because the screen went away: nobody is waiting (REQ-FE-010).
    }
  }

  /// Restores the account whose deletion is pending, with the credentials
  /// still in the form, after the user has confirmed it. Ignored unless the
  /// form is [SignInForm.restorable] and nothing is in flight.
  Future<void> restore({
    required String email,
    required String password,
  }) async {
    if (!state.restorable) return;
    if (state.request case ViewLoading<void>() || ViewSuccess<void>()) return;
    final credentials = Credentials(email: email, password: password);
    if (credentials.emailProblem != null ||
        credentials.passwordProblem != null) {
      return;
    }
    state = (
      request: const ViewState.loading(),
      emailProblem: null,
      passwordProblem: null,
      restorable: true,
    );
    final cancelToken = _inFlight = CancelToken();
    try {
      final update = await ref
          .read(authControllerProvider.notifier)
          .restoreAccount(credentials, cancelToken: cancelToken);
      if (!ref.mounted) return;
      state = update == TokenUpdate.discarded
          ? _restoreFailed(const AppError(AppErrorCode.internal))
          : _request(const ViewState.success(null));
    } on AppError catch (error) {
      if (ref.mounted) state = _restoreFailed(error);
    } on SignInCancelled {
      // Cancelled because the screen went away: nobody is waiting (REQ-FE-010).
    }
  }

  /// "Use a different account": back to an empty, idle form (S10-D10).
  void reset() => state = _idle;

  static SignInForm _request(ViewState<void> request) => (
    request: request,
    emailProblem: null,
    passwordProblem: null,
    restorable: false,
  );

  static SignInForm _failed(AppError error) => (
    request: ViewState.error(
      message: error.message,
      retryable: error.isRetryable,
    ),
    emailProblem: null,
    passwordProblem: null,
    restorable: error.code == AppErrorCode.accountDeletionPending,
  );

  /// A failed restoration. Past the window it can no longer be offered; a
  /// failure that a retry could fix (offline, rate limited) keeps the offer,
  /// and a retry is safe: an account restored meanwhile is signed in to.
  static SignInForm _restoreFailed(AppError error) => switch (error.code) {
    AppErrorCode.accountDeletionPending => (
      request: const ViewState.error(
        message: restoreWindowClosedMessage,
        retryable: false,
      ),
      emailProblem: null,
      passwordProblem: null,
      restorable: false,
    ),
    _ => (
      request: ViewState.error(
        message: error.message,
        retryable: error.isRetryable,
      ),
      emailProblem: null,
      passwordProblem: null,
      restorable: error.isRetryable,
    ),
  };
}
