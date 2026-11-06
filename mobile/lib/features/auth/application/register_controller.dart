/// The registration form's state — REQ-FE-001, REQ-FE-003, REQ-FE-010; ADR
/// 0011 (K1, K3, B9).
///
/// The request is a [ViewState], as sign-in's is: `Initial` the idle form,
/// `Loading` a request in flight, `Success` signed in (the guard then leaves
/// the screen), `Error` a catalog message. Field problems sit beside it, one
/// per field, and nothing is sent while any exists.
///
/// The server creates the account and issues no session (K1), so a created
/// account is then signed in with the same credentials. If that sign-in fails,
/// the account still exists: [RegisterForm.accountCreated] says so, and the
/// screen sends the user to sign in rather than offering to register again.
///
/// The provider is disposed with its screen, which cancels the request in
/// flight (REQ-FE-010).
library;

import 'package:dio/dio.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../../core/errors/app_error.dart';
import '../../../core/security/token_store.dart';
import '../../../shared/models/view_state.dart';
import '../domain/account.dart';
import '../domain/account_repository.dart';
import '../domain/auth_repository.dart';
import '../domain/credentials.dart';
import 'account_providers.dart';
import 'auth_controller.dart';

typedef RegisterForm = ({
  ViewState<void> request,
  AccountProblem? emailProblem,
  AccountProblem? passwordProblem,
  AccountProblem? confirmationProblem,
  AccountProblem? displayNameProblem,

  /// The account exists, but signing in to it failed.
  bool accountCreated,
});

const RegisterForm _idle = (
  request: ViewState<void>.initial(),
  emailProblem: null,
  passwordProblem: null,
  confirmationProblem: null,
  displayNameProblem: null,
  accountCreated: false,
);

final registerControllerProvider =
    NotifierProvider.autoDispose<RegisterController, RegisterForm>(
      RegisterController.new,
    );

class RegisterController extends Notifier<RegisterForm> {
  CancelToken? _inFlight;

  @override
  RegisterForm build() {
    ref.onDispose(() => _inFlight?.cancel());
    return _idle;
  }

  /// Checks what was typed, creates the account, then signs in to it. Ignored
  /// while a request is in flight, after success, and once the account exists.
  Future<void> submit({
    required String email,
    required String password,
    required String confirmation,
    String? displayName,
  }) async {
    if (state.accountCreated) return;
    if (state.request case ViewLoading<void>() || ViewSuccess<void>()) return;
    final registration = Registration(
      email: email,
      password: password,
      confirmation: confirmation,
      displayName: displayName,
    );
    if (!registration.isValid) {
      state = (
        request: const ViewState.initial(),
        emailProblem: registration.emailProblem,
        passwordProblem: registration.passwordProblem,
        confirmationProblem: registration.confirmationProblem,
        displayNameProblem: registration.displayNameProblem,
        accountCreated: false,
      );
      return;
    }
    state = _request(const ViewState.loading());
    final cancelToken = _inFlight = CancelToken();
    try {
      await ref
          .read(accountRepositoryProvider)
          .register(registration, cancelToken: cancelToken);
    } on AppError catch (error) {
      if (ref.mounted) state = _failed(error);
      return;
    } on AccountRequestCancelled {
      return; // the screen went away: nobody is waiting (REQ-FE-010)
    }
    if (!ref.mounted) return;
    await _signIn(registration, cancelToken);
  }

  Future<void> _signIn(Registration registration, CancelToken token) async {
    try {
      final update = await ref
          .read(authControllerProvider.notifier)
          .signIn(
            Credentials(
              email: registration.email,
              password: registration.password,
            ),
            cancelToken: token,
          );
      if (!ref.mounted) return;
      state = update == TokenUpdate.discarded
          ? _created(const AppError(AppErrorCode.internal))
          : _request(const ViewState.success(null));
    } on AppError catch (error) {
      if (ref.mounted) state = _created(error);
    } on SignInCancelled {
      // The screen went away; the account exists and can be signed in to.
    }
  }

  static RegisterForm _request(ViewState<void> request) => (
    request: request,
    emailProblem: null,
    passwordProblem: null,
    confirmationProblem: null,
    displayNameProblem: null,
    accountCreated: false,
  );

  static RegisterForm _failed(AppError error) => _request(
    ViewState.error(message: error.message, retryable: error.isRetryable),
  );

  static RegisterForm _created(AppError error) => (
    request: ViewState.error(message: error.message, retryable: false),
    emailProblem: null,
    passwordProblem: null,
    confirmationProblem: null,
    displayNameProblem: null,
    accountCreated: true,
  );
}
