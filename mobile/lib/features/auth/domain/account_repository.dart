/// Account repository contract — REQ-FE-001, REQ-FE-010; ADR 0011 (K1, D6,
/// D7, K3); section 47.1.
///
/// Registration and the signed-in user's own account (`/auth/me`), in domain
/// terms. Implementations turn every transport failure into an `AppError` from
/// the client catalog, so callers never see one.
library;

import 'package:dio/dio.dart';

import 'account.dart';

abstract interface class AccountRepository {
  /// Creates an account. No session is issued (K1): signing in is a separate
  /// step. An email already registered is
  /// `AppError(AppErrorCode.emailAlreadyRegistered)` (K3).
  Future<UserProfile> register(
    Registration registration, {
    CancelToken? cancelToken,
  });

  /// The signed-in user's profile, read again from the server.
  Future<UserProfile> fetchProfile({CancelToken? cancelToken});

  /// Changes only the fields [update] names (S8-D3), returning the profile as
  /// stored.
  Future<UserProfile> updateProfile(
    ProfileUpdate update, {
    CancelToken? cancelToken,
  });

  /// Asks for the account to be deleted, confirmed by its [password] (D6).
  /// Every session of the account ends on the server (D7). A wrong password is
  /// `AppError(AppErrorCode.invalidCredentials)`. Never cancelled: once sent,
  /// its answer is always awaited.
  Future<DeletionReceipt> requestDeletion(String password);
}

/// An account request cancelled because its screen went away (REQ-FE-010).
final class AccountRequestCancelled implements Exception {
  const AccountRequestCancelled();
}
