/// Whose session this is — the access token's `sub` (ADR 0011, REQ-SEC-007).
///
/// Used only to scope local rows to the user who created them, so queued work
/// is never sent under someone else's session. It is read from the token the
/// server issued and grants nothing: the server verifies every request.
///
/// Nothing here prints or stores a token; only the `sub` value leaves.
library;

import 'dart:convert';

import 'package:flutter_riverpod/flutter_riverpod.dart';

import 'session_tokens.dart';
import 'token_store.dart';

/// The `sub` claim of [tokens]' access token, or null when there is no session
/// or the token is not a readable JWT.
String? sessionOwnerOf(SessionTokens? tokens) {
  final token = tokens?.accessToken;
  if (token == null) return null;
  final parts = token.split('.');
  if (parts.length != 3) return null;
  try {
    final claims = jsonDecode(
      utf8.decode(base64Url.decode(base64Url.normalize(parts[1]))),
    );
    if (claims case {'sub': final String sub} when sub.isNotEmpty) return sub;
  } on FormatException {
    // Not base64 or not JSON: no owner.
  }
  return null;
}

/// Reads the current session's owner at the moment of the call.
typedef SessionOwner = String? Function();

final sessionOwnerProvider = Provider<SessionOwner>((ref) {
  final session = ref.watch(activeSessionProvider);
  return () => sessionOwnerOf(session.tokens);
});
