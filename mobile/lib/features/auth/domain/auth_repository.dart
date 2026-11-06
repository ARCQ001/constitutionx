/// Authentication repository contract — REQ-FE-001, REQ-FE-010; ADR 0011
/// (K1, F7).
///
/// The `Repository` layer for signing in and out, in domain terms: no
/// response and no envelope. Implementations turn every transport failure
/// into an `AppError` from the client catalog, so callers never see one. The
/// cancel token is Dio's, as REQ-FE-010 specifies.
library;

import 'package:dio/dio.dart';

import '../../../core/security/session_tokens.dart';
import 'credentials.dart';

abstract interface class AuthRepository {
  /// Exchanges [credentials] for a new session's tokens.
  ///
  /// Throws `AppError` on failure, or [SignInCancelled] when [cancelToken]
  /// was cancelled first.
  Future<SessionTokens> signIn(
    Credentials credentials, {
    CancelToken? cancelToken,
  });

  /// Restores an account whose deletion is pending, with its sign-in
  /// [credentials], and returns the new session's tokens (§47.1). No earlier
  /// session comes back. An account already active is
  /// `AppError(AppErrorCode.invalidTransition)`; one past its window stays
  /// `AppError(AppErrorCode.accountDeletionPending)`.
  ///
  /// Throws `AppError` on failure, or [SignInCancelled] when [cancelToken]
  /// was cancelled first.
  Future<SessionTokens> cancelDeletion(
    Credentials credentials, {
    CancelToken? cancelToken,
  });

  /// Ends on the server the session [tokens] belong to: the access token is
  /// denylisted and the refresh token's chain revoked (K1). Throws `AppError`.
  Future<void> signOut(SessionTokens tokens);

  /// Ends on the server a session whose [tokens] were issued but never held
  /// on this device (an account switch the user cancelled), with their own
  /// access token. Throws `AppError`.
  Future<void> discard(SessionTokens tokens);
}

/// A sign-in cancelled because its screen went away (REQ-FE-010). Nobody is
/// waiting for its answer, so it is not an error to show.
final class SignInCancelled implements Exception {
  const SignInCancelled();
}
