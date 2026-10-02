// An in-memory TokenStore for tests, with switchable failures.
//
// `writeGate` holds a write open until the test completes it, which is how a
// test overlaps a write with a sign-out without any timer. `log` is shared
// with the fake API so tests can assert the order of writes and requests.

import 'dart:async';

import 'package:constitutionx/core/security/session_tokens.dart';
import 'package:constitutionx/core/security/token_store.dart';

class StorageFailure implements Exception {
  const StorageFailure();
}

class FakeTokenStore implements TokenStore {
  FakeTokenStore({this.stored, this.log});

  SessionTokens? stored;
  final List<String>? log;
  bool failReads = false;
  bool failWrites = false;
  bool failClears = false;
  Completer<void>? writeGate;
  int writes = 0;
  int clears = 0;

  @override
  Future<SessionTokens?> read() async {
    log?.add('store.read');
    if (failReads) throw const StorageFailure();
    return stored;
  }

  @override
  Future<void> write(SessionTokens tokens) async {
    log?.add('store.write');
    writes++;
    final gate = writeGate;
    if (gate != null) await gate.future;
    if (failWrites) throw const StorageFailure();
    stored = tokens;
  }

  @override
  Future<void> clear() async {
    log?.add('store.clear');
    clears++;
    if (failClears) throw const StorageFailure();
    stored = null;
  }
}

final fixtureTime = DateTime.utc(2026, 10, 1, 12);

/// A session whose tokens are the given fixture strings.
SessionTokens sessionOf(String access, String refresh) => SessionTokens(
  accessToken: access,
  refreshToken: refresh,
  accessExpiresAt: fixtureTime.add(const Duration(minutes: 15)),
  refreshExpiresAt: fixtureTime.add(const Duration(days: 30)),
);
