/// Token storage — REQ-FE-005; ADR 0011 (Mobile, D15, F9); Stage 9 decisions
/// S9-D6 and S9-D10.
///
/// [SecureTokenStore] keeps the session in the platform's secure storage under
/// one key, [sessionStorageKey], as one JSON value, so the pair is written and
/// cleared together. On iOS the item is readable once the device has been
/// unlocked after a restart, and never moves to another device; Android keeps
/// the package defaults. A stored value that cannot be read back as a session
/// is treated as signed out and removed (S9-D6).
///
/// [ActiveSession] is the session in memory: requests take their token from it
/// and never read storage. Its changes run one after another, and every
/// sign-in or sign-out begins a new generation, so a refresh that finishes
/// after the session it belonged to has ended cannot keep its result (S9-D10).
library;

import 'dart:convert';

import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_secure_storage/flutter_secure_storage.dart';

import 'session_tokens.dart';

/// The one secure-storage key the app writes.
const sessionStorageKey = 'cx.session.v1';

abstract interface class TokenStore {
  Future<SessionTokens?> read();

  Future<void> write(SessionTokens tokens);

  Future<void> clear();
}

class SecureTokenStore implements TokenStore {
  const SecureTokenStore([this.storage = defaultStorage]);

  static const defaultStorage = FlutterSecureStorage(
    iOptions: IOSOptions(
      accessibility: KeychainAccessibility.first_unlock_this_device,
    ),
  );

  final FlutterSecureStorage storage;

  @override
  Future<SessionTokens?> read() async {
    final raw = await storage.read(key: sessionStorageKey);
    if (raw == null) return null;
    final tokens = _decode(raw);
    if (tokens == null) await clear(); // S9-D6: unreadable means signed out
    return tokens;
  }

  @override
  Future<void> write(SessionTokens tokens) =>
      storage.write(key: sessionStorageKey, value: jsonEncode(tokens.toJson()));

  @override
  Future<void> clear() => storage.delete(key: sessionStorageKey);

  static SessionTokens? _decode(String raw) {
    try {
      final value = jsonDecode(raw);
      if (value case <String, Object?>{
        'accessToken': final String access,
        'refreshToken': final String refresh,
        'accessExpiresAt': String(),
        'refreshExpiresAt': String(),
      } when access.isNotEmpty && refresh.isNotEmpty) {
        return SessionTokens.fromJson(value);
      }
    } on FormatException {
      // Not JSON, or a time that does not parse: unreadable, like any other.
    }
    return null;
  }
}

/// What became of tokens handed to an [ActiveSession] (S9-D6, S9-D10).
enum TokenUpdate {
  /// Stored, then held: in use now and after a restart.
  stored,

  /// Storage failed, so held for this run only: a cold start may then sign
  /// the user out (S9-D6).
  heldInMemory,

  /// The session ended or was replaced first: neither stored nor held.
  discarded,
}

class ActiveSession {
  ActiveSession(this._store);

  final TokenStore _store;
  SessionTokens? _tokens;
  int _generation = 0;
  Future<void> _queue = Future<void>.value();

  /// The tokens requests use now; null when signed out.
  SessionTokens? get tokens => _tokens;

  /// Changes with every sign-in and sign-out (S9-D10).
  int get generation => _generation;

  /// Loads the stored session once, before the app starts. A storage failure
  /// begins signed out without removing what is stored: the platform may only
  /// be unavailable for now.
  Future<SessionTokens?> restore() {
    final generation = _generation;
    return _serially(() async {
      SessionTokens? stored;
      try {
        stored = await _store.read();
      } on Exception {
        stored = null;
      }
      if (generation == _generation) _tokens = stored;
      return _tokens;
    });
  }

  /// Begins a new session (sign-in), replacing any other.
  Future<TokenUpdate> start(SessionTokens tokens) {
    final generation = ++_generation;
    _tokens = null;
    return _serially(() => _hold(tokens, generation));
  }

  /// Replaces the tokens after a refresh that began in [generation]; they are
  /// stored before they are used (S9-D6).
  Future<TokenUpdate> rotate(SessionTokens tokens, {required int generation}) =>
      _serially(() => _hold(tokens, generation));

  /// Ends the session (sign-out or a refused refresh): requests stop sending
  /// its token at once, and the stored copy is removed after any change
  /// already under way.
  Future<void> clear() {
    _generation++;
    _tokens = null;
    return _serially(_store.clear);
  }

  Future<TokenUpdate> _hold(SessionTokens tokens, int generation) async {
    if (generation != _generation) return TokenUpdate.discarded;
    var update = TokenUpdate.stored;
    try {
      await _store.write(tokens);
    } on Exception {
      update = TokenUpdate.heldInMemory; // S9-D6
    }
    // A sign-out during the write queued its removal after this change.
    if (generation != _generation) return TokenUpdate.discarded;
    _tokens = tokens;
    return update;
  }

  Future<T> _serially<T>(Future<T> Function() change) {
    final result = _queue.then((_) => change());
    _queue = result.then<void>((_) {}, onError: (Object _) {});
    return result;
  }
}

final tokenStoreProvider = Provider<TokenStore>(
  (ref) => const SecureTokenStore(),
);

final activeSessionProvider = Provider<ActiveSession>(
  (ref) => ActiveSession(ref.watch(tokenStoreProvider)),
);
