// The client, request ids and the debug log — REQ-FE-007, REQ-FE-010;
// ADR 0011 (C2, Mobile); Stage 9 decision S9-D11. Tokens are fixture strings.

import 'package:constitutionx/core/config/app_config.dart';
import 'package:constitutionx/core/network/api_client.dart';
import 'package:constitutionx/core/network/api_interceptors.dart';
import 'package:constitutionx/core/network/auth_interceptor.dart';
import 'package:constitutionx/core/security/session_signal.dart';
import 'package:constitutionx/core/security/token_store.dart';
import 'package:dio/dio.dart';
import 'package:flutter/foundation.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';

import '../../../support/fake_api_adapter.dart';
import '../../../support/fake_token_store.dart';

final _config = AppConfig.resolve(
  rawBaseUrl: 'https://api.example.test',
  rawEnvironment: 'development',
);
final _hex32 = RegExp(r'^[0-9a-f]{32}$');

Future<(Dio, FakeApiAdapter, List<String>)> _client({
  bool debugLogging = true,
}) async {
  final store = FakeTokenStore(stored: sessionOf('access-1', 'refresh-1'));
  final session = ActiveSession(store);
  await session.restore();
  final api = FakeApiAdapter();
  final lines = <String>[];
  final dio = buildApiClient(
    config: _config,
    session: session,
    signal: SessionSignal(),
    debugLogging: debugLogging,
    log: lines.add,
    adapter: api,
  );
  return (dio, api, lines);
}

/// This client's interceptors, in order, without the one Dio always adds.
List<Type> _ours(Dio dio) => [
  for (final i in dio.interceptors)
    if (i is RequestIdInterceptor ||
        i is DebugLogInterceptor ||
        i is AuthInterceptor)
      i.runtimeType,
];

void main() {
  test('a request id is 32 hexadecimal characters, new every time', () {
    final ids = {for (var i = 0; i < 1000; i++) newRequestId()};

    expect(ids, hasLength(1000));
    expect(ids.every(_hex32.hasMatch), isTrue);
  });

  test('every attempt — the refresh and the retry too — carries its own '
      'request id (ADR 0011, C2)', () async {
    final (dio, api, _) = await _client();
    final answers = [
      json(401, envelope('AUTH_SESSION_EXPIRED')),
      json(200, {'data': 'me'}),
    ];
    api
      ..on('GET', '/me', (_) => answers.removeAt(0))
      ..on('POST', '/auth/refresh', (_) => json(200, tokenPair('a-2', 'r-2')));

    await dio.get<Object?>('/me');

    expect(
      [for (final r in api.requests) '${r.method} ${r.path}'],
      ['GET /me', 'POST /auth/refresh', 'GET /me'],
    );
    final ids = [for (final r in api.requests) '${r.headers[requestIdHeader]}'];
    expect(ids.every(_hex32.hasMatch), isTrue);
    expect(ids.toSet(), hasLength(3));
  });

  test('the debug log is method, path, status and latency — never a header, '
      'body, query string or token (REQ-FE-007)', () async {
    final (dio, api, lines) = await _client();
    api.on('POST', '/me', (_) => json(201, {'data': 'secret-response'}));
    api.on('GET', '/gone', (_) => json(404, envelope('RESOURCE_NOT_FOUND')));
    api.on('GET', '/away', offline);

    await dio.post<Object?>(
      '/me',
      queryParameters: {'q': 'secret-query'},
      data: {'password': 'secret-body'},
      options: Options(headers: {'X-Custom': 'secret-header'}),
    );
    for (final path in ['/gone', '/away']) {
      await expectLater(dio.get<Object?>(path), throwsA(isA<DioException>()));
    }

    // one line per attempt: the unreachable read is attempted twice (a broken
    // connection gets one more try), each attempt logged on its own
    expect(lines, hasLength(4));
    expect(lines[0], matches(RegExp(r'^POST /api/v1/me 201 \d+ms$')));
    expect(lines[1], matches(RegExp(r'^GET /api/v1/gone 404 \d+ms$')));
    expect(lines[2], matches(RegExp(r'^GET /api/v1/away - \d+ms$')));
    expect(lines[3], matches(RegExp(r'^GET /api/v1/away - \d+ms$')));
    final all = lines.join('\n');
    for (final private in [
      'access-1',
      'Bearer',
      'Authorization',
      requestIdHeader,
      'X-Custom',
      'secret-header',
      'secret-query',
      'secret-body',
      'secret-response',
      '?',
    ]) {
      expect(all, isNot(contains(private)));
    }
  });

  test('an attempt that never started its clock logs no latency', () async {
    final api = FakeApiAdapter();
    final lines = <String>[];
    final dio = Dio()
      ..httpClientAdapter = api
      ..interceptors.addAll([
        // Refused before the log's own onRequest ran.
        InterceptorsWrapper(
          onRequest: (options, handler) =>
              handler.reject(DioException(requestOptions: options), true),
        ),
        DebugLogInterceptor(lines.add),
      ]);

    await expectLater(dio.get<Object?>('/x'), throwsA(isA<DioException>()));

    expect(lines, ['GET /x - -']);
  });

  test('release builds install no logger; others log to debugPrint by '
      'default', () async {
    final (silent, _, _) = await _client(debugLogging: false);
    final (logging, _, _) = await _client();

    expect(_ours(silent), [RequestIdInterceptor, AuthInterceptor]);
    expect(_ours(logging), [
      RequestIdInterceptor,
      DebugLogInterceptor,
      AuthInterceptor,
    ]);
    for (final dio in [silent, logging]) {
      // Dio's own logger prints headers and bodies; it is never installed.
      expect(dio.interceptors.whereType<LogInterceptor>(), isEmpty);
    }
    expect(kReleaseMode, isFalse); // so the default here is to log

    final printed = <String?>[];
    final original = debugPrint;
    debugPrint = (message, {wrapWidth}) => printed.add(message);
    addTearDown(() => debugPrint = original);
    final api = FakeApiAdapter()..on('GET', '/me', (_) => json(200, null));
    final store = FakeTokenStore();
    final dio = buildApiClient(
      config: _config,
      session: ActiveSession(store),
      signal: SessionSignal(),
      adapter: api,
    );
    await dio.get<Object?>('/me');

    expect(printed.single, matches(RegExp(r'^GET /api/v1/me 200 \d+ms$')));
  });

  test(
    'the client targets /api/v1 with the contract timeouts and JSON',
    () async {
      final (dio, _, _) = await _client();

      expect(dio.options.baseUrl, 'https://api.example.test/api/v1');
      expect(dio.options.connectTimeout, const Duration(seconds: 10));
      expect(dio.options.receiveTimeout, const Duration(seconds: 20));
      expect(dio.options.contentType, Headers.jsonContentType);
      expect(dio.options.responseType, ResponseType.json);
    },
  );

  group('providers (S9-D11)', () {
    test('the client is built from the overridden configuration, and its '
        'client and session signal close with the container', () async {
      final container = ProviderContainer(
        overrides: [
          appConfigProvider.overrideWithValue(_config),
          tokenStoreProvider.overrideWithValue(FakeTokenStore()),
        ],
      );
      final closed = container.read(sessionSignalProvider).signOuts.toList();

      final dio = container.read(apiClientProvider);
      container.dispose();

      expect(dio.options.baseUrl, 'https://api.example.test/api/v1');
      expect(await closed, isEmpty); // the stream ended with the container
      await expectLater(
        dio.get<Object?>('/me'),
        throwsA(
          isA<DioException>().having(
            (e) => '${e.message}',
            'message',
            contains("can't establish a new connection after it was closed"),
          ),
        ),
      );
    });

    test('without an overridden configuration the client fails loudly', () {
      final container = ProviderContainer();
      addTearDown(container.dispose);

      expect(
        () => container.read(apiClientProvider),
        throwsA(
          predicate(
            (Object? e) => '$e'.contains('appConfigProvider has not been'),
          ),
        ),
      );
    });

    test('by default the session is kept in secure storage', () {
      final container = ProviderContainer();
      addTearDown(container.dispose);

      expect(container.read(tokenStoreProvider), isA<SecureTokenStore>());
      expect(container.read(activeSessionProvider).tokens, isNull);
    });
  });
}
