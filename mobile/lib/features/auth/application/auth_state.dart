/// Whether this device has a session — REQ-FE-009; ADR 0011 (Mobile); Stage
/// 10 decision S10-D2.
///
/// Two states, because only two can be observed. The stored session is read
/// before the first frame, so nothing ever waits on a restore, and a refresh
/// is invisible to everything but the request it serves. A sign-in in
/// progress belongs to the sign-in form's own state. The redirect guard reads
/// this alone.
library;

import 'package:freezed_annotation/freezed_annotation.dart';

part 'auth_state.freezed.dart';

@freezed
sealed class AuthState with _$AuthState {
  /// No session: only the public routes can be reached.
  const factory AuthState.signedOut() = SignedOut;

  /// A session exists; its tokens are held by `ActiveSession`.
  const factory AuthState.signedIn() = SignedIn;
}
