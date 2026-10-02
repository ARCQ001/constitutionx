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
/// The provider is disposed with its screen, and disposing it cancels the
/// sign-in in flight (REQ-FE-010).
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
});

const SignInForm _idle = (
  request: ViewState<void>.initial(),
  emailProblem: null,
  passwordProblem: null,
);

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

  /// "Use a different account": back to an empty, idle form (S10-D10).
  void reset() => state = _idle;

  static SignInForm _request(ViewState<void> request) =>
      (request: request, emailProblem: null, passwordProblem: null);

  static SignInForm _failed(AppError error) => _request(
    ViewState.error(message: error.message, retryable: error.isRetryable),
  );
}
