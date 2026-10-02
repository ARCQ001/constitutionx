// Token storage and the session in memory — REQ-FE-005, REQ-FE-007; ADR 0011
// (Mobile, D15, F9); Stage 9 decisions S9-D6 and S9-D10. Tokens are fixture
// strings.
//
// Secure storage runs on the plugin's in-memory test platform, and the map it
// is given is the platform's whole contents, so a test sees exactly what was
// written. Overlaps are decided by a write gate the test opens, never by time.

import 'dart:async';
import 'dart:convert';

import 'package:constitutionx/core/network/token_refresher.dart';
import 'package:constitutionx/core/security/session_signal.dart';
import 'package:constitutionx/core/security/session_tokens.dart';
import 'package:constitutionx/core/security/token_store.dart';
import 'package:dio/dio.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:flutter_test/flutter_test.dart';

import '../../../support/fake_api_adapter.dart';
import '../../../support/fake_token_store.dart';

/// Secure storage holding [initial]; the map returned is what it holds from
/// then on.
Map<String, String> _secureStorage(Map<String, String> initial) {
  final contents = {...initial};
  FlutterSecureStorage.setMockInitialValues(contents);
  return contents;
}

/// A `TokenPair` response's `data` (ADR 0011, K1).
const _pair = <String, Object?>{
  'token_type': 'Bearer',
  'access_token': 'access-1',
  'expires_in': 900,
  'refresh_token': 'refresh-1',
  'refresh_expires_in': 2591999,
};

final _first = sessionOf('access-1', 'refresh-1');
final _second = sessionOf('access-2', 'refresh-2');

/// Lets every pending microtask run, 50 turns; no timer is involved.
Future<void> _settle() =>
    Future.forEach(List.filled(50, 0), (_) => Future<void>.value());

void main() {
  group('SecureTokenStore', () {
    const store = SecureTokenStore();

    test('the session is one value under one key, read back whole and '
        'removed on its own', () async {
      final contents = _secureStorage({'unrelated': 'kept'});

      await store.write(_first);

      expect(sessionStorageKey, 'cx.session.v1');
      expect(contents.keys.toSet(), {'unrelated', sessionStorageKey});
      expect(jsonDecode(contents[sessionStorageKey]!), {
        'accessToken': 'access-1',
        'refreshToken': 'refresh-1',
        'accessExpiresAt': '2026-10-01T12:15:00.000Z',
        'refreshExpiresAt': '2026-10-31T12:00:00.000Z',
      });
      expect(await store.read(), _first);

      await store.clear();
      expect(contents, {'unrelated': 'kept'});
      expect(await store.read(), isNull);
    });

    test('nothing stored reads as signed out, removing nothing', () async {
      final contents = _secureStorage({'unrelated': 'kept'});

      expect(await store.read(), isNull);
      expect(contents, {'unrelated': 'kept'});
    });

    test('a stored value that is not a session reads as signed out, and is '
        'removed (S9-D6)', () async {
      final valid = _first.toJson();
      final unreadable = [
        '',
        'not json',
        'null',
        '"access-1"',
        '[]',
        '{}',
        jsonEncode({...valid}..remove('refreshToken')),
        jsonEncode({...valid, 'accessToken': 42}),
        jsonEncode({...valid, 'accessToken': ''}),
        jsonEncode({...valid, 'refreshToken': ''}),
        jsonEncode({...valid, 'accessExpiresAt': 'not a time'}),
        jsonEncode({...valid, 'refreshExpiresAt': null}),
      ];
      for (final raw in unreadable) {
        final contents = _secureStorage({
          sessionStorageKey: raw,
          'unrelated': 'kept',
        });

        expect(await store.read(), isNull, reason: raw);
        expect(contents, {'unrelated': 'kept'}, reason: raw);
      }
    });

    test('iOS releases it after the first unlock, to this device only; '
        'Android keeps the package defaults (ADR 0011)', () {
      final storage = store.storage;
      // What the plugin hands the platform on each system.
      final ios = storage.iOptions.params;

      expect(storage, same(SecureTokenStore.defaultStorage));
      expect(
        storage.iOptions.accessibility,
        KeychainAccessibility.first_unlock_this_device,
      );
      expect(ios['accessibility'], 'first_unlock_this_device');
      expect(ios['synchronizable'], 'false'); // never in iCloud Keychain
      expect(storage.aOptions.params, AndroidOptions.defaultOptions.params);
    });
  });

  group('SessionTokens', () {
    test('a TokenPair becomes a session that expires after the lifetimes the '
        'server gave, in UTC (ADR 0011, K1)', () {
      for (final receivedAt in [fixtureTime, fixtureTime.toLocal()]) {
        final tokens = SessionTokens.fromTokenPair(
          _pair,
          receivedAt: receivedAt,
        );

        expect(tokens.accessToken, 'access-1');
        expect(tokens.refreshToken, 'refresh-1');
        expect(
          tokens.accessExpiresAt,
          fixtureTime.add(const Duration(seconds: 900)),
        );
        expect(
          tokens.refreshExpiresAt,
          fixtureTime.add(const Duration(seconds: 2591999)),
        );
      }
    });

    test('anything else is refused, so it is never stored or sent', () {
      final malformed = <Object?>[
        null,
        'access-1',
        <String, Object?>{},
        {..._pair, 'token_type': 'bearer'},
        {..._pair, 'access_token': ''},
        {..._pair, 'refresh_token': ''},
        {..._pair, 'access_token': 42},
        {..._pair, 'expires_in': 0},
        {..._pair, 'refresh_expires_in': -1},
        {..._pair, 'expires_in': '900'},
        {..._pair}..remove('refresh_token'),
      ];
      for (final data in malformed) {
        expect(
          () => SessionTokens.fromTokenPair(data, receivedAt: fixtureTime),
          throwsFormatException,
          reason: '$data',
        );
      }
    });

    test('a session never prints its tokens (REQ-FE-007)', () {
      final tokens = sessionOf('access-secret', 'refresh-secret');

      expect(
        '$tokens',
        'SessionTokens(accessExpiresAt: 2026-10-01 12:15:00.000Z, '
            'refreshExpiresAt: 2026-10-31 12:00:00.000Z)',
      );
      for (final text in [
        '${[tokens]}',
        '${tokens.copyWith()}',
      ]) {
        expect(text, isNot(contains('secret')));
      }
    });

    test('it survives a JSON round trip and compares by value', () {
      expect(SessionTokens.fromJson(_first.toJson()), _first);
      expect(_first, sessionOf('access-1', 'refresh-1'));
      expect(_first.hashCode, sessionOf('access-1', 'refresh-1').hashCode);
      expect(_first, isNot(sessionOf('access-1', 'refresh-2')));
    });
  });

  group('ActiveSession', () {
    test('restore loads the stored session before the app starts', () async {
      final session = ActiveSession(FakeTokenStore(stored: _first));
      expect(session.tokens, isNull);

      expect(await session.restore(), _first);
      expect(session.tokens, _first);
      expect(await ActiveSession(FakeTokenStore()).restore(), isNull);
    });

    test('sign-in stores the session before using it', () async {
      final store = FakeTokenStore()..writeGate = Completer<void>();
      final session = ActiveSession(store);

      final started = session.start(_first);
      await _settle();
      expect((store.writes, session.tokens), (1, null)); // still writing
      store.writeGate!.complete();

      expect(await started, TokenUpdate.stored);
      expect((session.tokens, store.stored), (_first, _first));
      expect(session.generation, 1);
    });

    test('a refreshed pair is kept only within the session it was refreshed '
        'for (S9-D10)', () async {
      final store = FakeTokenStore();
      final session = ActiveSession(store);
      await session.start(_first);
      final generation = session.generation;

      final rotated = session.rotate(_second, generation: generation);
      expect(await rotated, TokenUpdate.stored);
      expect((session.tokens, store.stored), (_second, _second));

      await session.clear();
      final late = session.rotate(_first, generation: generation);
      expect(await late, TokenUpdate.discarded);
      expect((session.tokens, store.stored, store.writes), (null, null, 2));
    });

    test('sign-out stops the token at once; a write under way is discarded, '
        'and the stored copy is removed after it (S9-D10)', () async {
      final log = <String>[];
      final store = FakeTokenStore(log: log);
      final session = ActiveSession(store);
      await session.start(_first);
      final generation = session.generation;
      store.writeGate = Completer<void>();
      final rotated = session.rotate(_second, generation: generation);
      await _settle(); // the write is under way

      final cleared = session.clear();
      expect(session.tokens, isNull); // at once
      expect(session.generation, generation + 1);
      store.writeGate!.complete();

      expect(await rotated, TokenUpdate.discarded);
      await cleared;
      expect((session.tokens, store.stored), (null, null));
      expect(log, ['store.write', 'store.write', 'store.clear']);
    });

    test('a restore overtaken by a sign-in keeps the newer session', () async {
      final session = ActiveSession(FakeTokenStore(stored: _first));

      final restored = session.restore();
      final started = session.start(_second);

      expect(await restored, isNull);
      expect(await started, TokenUpdate.stored);
      expect(session.tokens, _second);
    });

    test('the session provider uses the store provider', () async {
      final container = ProviderContainer(
        overrides: [
          tokenStoreProvider.overrideWithValue(FakeTokenStore(stored: _first)),
        ],
      );
      addTearDown(container.dispose);

      final session = container.read(activeSessionProvider);

      expect(await session.restore(), _first);
      expect(container.read(activeSessionProvider), same(session));
    });
  });

  group('storage failures (S9-D6)', () {
    test('a failed read begins signed out and keeps the stored copy', () async {
      final store = FakeTokenStore(stored: _first)..failReads = true;
      final session = ActiveSession(store);

      expect(await session.restore(), isNull);
      expect(session.tokens, isNull);
      expect((store.clears, store.stored), (0, _first));
    });

    test('a failed write keeps the session in memory for this run', () async {
      final store = FakeTokenStore()..failWrites = true;
      final session = ActiveSession(store);

      expect(await session.start(_first), TokenUpdate.heldInMemory);
      expect((session.tokens, store.stored), (_first, null));
    });

    test('a failed removal is reported, and later changes still run', () async {
      final store = FakeTokenStore(stored: _first)..failClears = true;
      final session = ActiveSession(store);
      await session.restore();

      final cleared = session.clear();
      final started = session.start(_second);

      expect(session.tokens, isNull);
      await expectLater(cleared, throwsA(isA<StorageFailure>()));
      expect(await started, TokenUpdate.stored);
      expect(session.tokens, _second);
    });

    test('a refused refresh still ends the session and signals sign-out when '
        'the stored copy cannot be removed', () async {
      final store = FakeTokenStore(stored: _first)..failClears = true;
      final session = ActiveSession(store);
      await session.restore();
      final signal = SessionSignal();
      final signOuts = signal.signOuts.length;
      final refused = json(401, envelope('AUTH_SESSION_EXPIRED'));
      final api = FakeApiAdapter()..on('POST', refreshPath, (_) => refused);
      final refresher = TokenRefresher(
        dio: Dio()..httpClientAdapter = api,
        session: session,
        signal: signal,
      );

      expect(await refresher.refresh(), isA<RefreshRejected>());
      expect((session.tokens, store.clears), (null, 1));
      await signal.close();
      expect(await signOuts, 1);
    });
  });
}
