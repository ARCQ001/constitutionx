/// Signing in, signing out and ending a session — REQ-FE-001, REQ-CACHE-010;
/// ADR 0011 (Mobile); Stage 10 decisions S10-D4 and S10-D10.
///
/// The `UseCase` layer between the auth controller and the repository.
library;

import 'package:dio/dio.dart';

import '../../../core/errors/app_error.dart';
import '../../../core/security/session_tokens.dart';
import '../../../core/security/token_store.dart';
import '../domain/auth_repository.dart';
import '../domain/credentials.dart';
import 'account_switch.dart';

/// Exchanges credentials for a session and holds it.
class SignIn {
  const SignIn(this._repository, this._admit);

  final AuthRepository _repository;
  final AdmitSession _admit;

  /// Stores the new session before it is used, or holds it for this run if
  /// storage fails (S9-D6) — once any account switch is confirmed and
  /// cleaned up ([AdmitSession]). Throws as [AuthRepository.signIn] does, or
  /// `accountSwitchCancelled` / `localDataCleanupFailed`.
  Future<TokenUpdate> call(
    Credentials credentials, {
    CancelToken? cancelToken,
  }) async {
    final tokens = await _repository.signIn(
      credentials,
      cancelToken: cancelToken,
    );
    return _admit(tokens);
  }
}

/// Restores an account whose deletion is pending and holds its new session
/// (§47.1).
///
/// If the account is already active — an earlier attempt succeeded but its
/// answer was lost, say — the same credentials sign in instead, so a retry
/// never strands a restored account. Only the freshly issued tokens are held.
class RestoreAccount {
  const RestoreAccount(this._repository, this._admit);

  final AuthRepository _repository;
  final AdmitSession _admit;

  /// Throws as [AuthRepository.cancelDeletion] does, except that an account
  /// already active is signed in to.
  Future<TokenUpdate> call(
    Credentials credentials, {
    CancelToken? cancelToken,
  }) async {
    SessionTokens tokens;
    try {
      tokens = await _repository.cancelDeletion(
        credentials,
        cancelToken: cancelToken,
      );
    } on AppError catch (error) {
      if (error.code != AppErrorCode.invalidTransition) rethrow;
      tokens = await _repository.signIn(credentials, cancelToken: cancelToken);
    }
    return _admit(tokens);
  }
}

/// Ends the session on this device: its tokens leave memory at once, then
/// storage.
class EndSession {
  const EndSession(this._session);

  final ActiveSession _session;

  Future<void> call() async {
    try {
      await _session.clear();
    } on Exception {
      // Storage could not remove its copy. The tokens are already gone from
      // memory; a cold start may restore the copy, and then only a live
      // session on the server would sign the user back in (S9-D6).
    }
  }
}

/// Ends the session on the server, then on this device whatever the server
/// answered.
class SignOut {
  const SignOut(this._repository, this._session);

  final AuthRepository _repository;
  final ActiveSession _session;

  Future<void> call() async {
    final tokens = _session.tokens;
    try {
      // Sent while the session is live: its bearer comes from it (S10-D4).
      if (tokens != null) await _repository.signOut(tokens);
    } on AppError {
      // Offline, refused or failed: this device signs out all the same.
    } finally {
      await EndSession(_session)();
    }
  }
}
