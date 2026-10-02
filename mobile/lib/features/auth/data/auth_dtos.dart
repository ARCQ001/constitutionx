/// Request bodies for the auth endpoints — ADR 0011 (K1).
///
/// Only requests are modelled here. A `TokenPair` answer is read by
/// `SessionTokens.fromTokenPair`, the parser the refresh path uses too.
///
/// These classes have no `toString` of their own, so printing one shows only
/// its type, never the password or token it carries (REQ-FE-007).
library;

import 'package:json_annotation/json_annotation.dart';

import '../domain/credentials.dart';

part 'auth_dtos.g.dart';

/// The `POST /auth/login` body: `{"email", "password"}`.
@JsonSerializable(createFactory: false)
class LoginRequest {
  const LoginRequest({required this.email, required this.password});

  LoginRequest.from(Credentials credentials)
    : this(email: credentials.email, password: credentials.password);

  final String email;
  final String password;

  Map<String, Object?> toJson() => _$LoginRequestToJson(this);
}

/// The `POST /auth/logout` body: `{"refresh_token"}`.
@JsonSerializable(createFactory: false, fieldRename: FieldRename.snake)
class LogoutRequest {
  const LogoutRequest({required this.refreshToken});

  final String refreshToken;

  Map<String, Object?> toJson() => _$LogoutRequestToJson(this);
}
