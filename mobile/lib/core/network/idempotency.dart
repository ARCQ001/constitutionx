/// Idempotency keys and client identifiers — section 9.5 (REQ-API-009, spec
/// v3.4 REQ-API-014), REQ-CACHE-006.
///
/// A key is a random version 4 UUID from a cryptographically secure source:
/// 36 characters of hexadecimal and `-`, inside the server's pattern
/// (`^[A-Za-z0-9._:-]{8,128}$`). It is generated once per operation and stored
/// with the request it belongs to, never regenerated for a retry.
library;

import 'dart:math';

const idempotencyHeader = 'Idempotency-Key';

/// Marks a request that may only be sent under the session of this owner
/// (the session `sub`). See `AuthInterceptor`.
const requestOwnerExtra = 'cx_owner';

final _secure = Random.secure();

/// A new random UUID (version 4, RFC 4122 variant).
String newUuidV4() {
  final bytes = List<int>.generate(16, (_) => _secure.nextInt(256));
  bytes[6] = (bytes[6] & 0x0f) | 0x40;
  bytes[8] = (bytes[8] & 0x3f) | 0x80;
  final hex = [for (final b in bytes) b.toRadixString(16).padLeft(2, '0')];
  return [
    hex.sublist(0, 4).join(),
    hex.sublist(4, 6).join(),
    hex.sublist(6, 8).join(),
    hex.sublist(8, 10).join(),
    hex.sublist(10, 16).join(),
  ].join('-');
}

/// A new idempotency key.
String newIdempotencyKey() => newUuidV4();
