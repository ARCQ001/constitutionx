/// The signed-in session's credentials — ADR 0011 (K1 `TokenPair`, Mobile);
/// REQ-FE-005, REQ-FE-007.
///
/// Held in memory by `ActiveSession` and stored as one JSON value by
/// `SecureTokenStore`. The expiry times are this device's receipt time plus the
/// lifetimes the server gave, so they are local estimates: the server stays the
/// authority, and a 401 ends the session whatever they say.
///
/// A credential is never printed: [toString] names the expiry times only, and
/// Freezed's own `toString` is switched off so it cannot add the tokens back.
library;

import 'package:freezed_annotation/freezed_annotation.dart';

part 'session_tokens.freezed.dart';
part 'session_tokens.g.dart';

@Freezed(toStringOverride: false)
abstract class SessionTokens with _$SessionTokens {
  const factory SessionTokens({
    required String accessToken,
    required String refreshToken,
    required DateTime accessExpiresAt,
    required DateTime refreshExpiresAt,
  }) = _SessionTokens;

  const SessionTokens._();

  factory SessionTokens.fromJson(Map<String, Object?> json) =>
      _$SessionTokensFromJson(json);

  /// The pair in a `TokenPair` response's `data` (K1), received at
  /// [receivedAt].
  ///
  /// Throws [FormatException] for anything else, so a malformed answer is
  /// never stored or sent.
  factory SessionTokens.fromTokenPair(
    Object? data, {
    required DateTime receivedAt,
  }) {
    if (data
        case {
          'token_type': 'Bearer',
          'access_token': final String access,
          'expires_in': final int accessSeconds,
          'refresh_token': final String refresh,
          'refresh_expires_in': final int refreshSeconds,
        }
        when access.isNotEmpty &&
            refresh.isNotEmpty &&
            accessSeconds > 0 &&
            refreshSeconds > 0) {
      final at = receivedAt.toUtc();
      return SessionTokens(
        accessToken: access,
        refreshToken: refresh,
        accessExpiresAt: at.add(Duration(seconds: accessSeconds)),
        refreshExpiresAt: at.add(Duration(seconds: refreshSeconds)),
      );
    }
    throw const FormatException('not a token pair');
  }

  @override
  String toString() =>
      'SessionTokens(accessExpiresAt: $accessExpiresAt, '
      'refreshExpiresAt: $refreshExpiresAt)';
}
