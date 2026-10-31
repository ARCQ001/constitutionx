// One more attempt for a read whose connection broke before any answer: an idle
// keep-alive connection the server had closed (seen through `adb reverse`,
// 1 Nov 2026). Tokens are fixture strings.

import 'dart:io';

import 'package:constitutionx/core/config/app_config.dart';
import 'package:constitutionx/core/errors/app_error.dart';
import 'package:constitutionx/core/network/api_client.dart';
import 'package:constitutionx/core/network/api_error_mapper.dart';
import 'package:constitutionx/core/security/session_signal.dart';
import 'package:constitutionx/core/security/token_store.dart';
import 'package:dio/dio.dart';
import 'package:dio/io.dart';
import 'package:flutter_test/flutter_test.dart';

import '../../../support/fake_api_adapter.dart';
import '../../../support/fake_token_store.dart';

final _config = AppConfig.resolve(
  rawBaseUrl: 'https://api.example.test',
  rawEnvironment: 'development',
);

Future<(Dio, FakeApiAdapter)> _client() async {
  final session = ActiveSession(
    FakeTokenStore(stored: sessionOf('access-1', 'refresh-1')),
  );
  await session.restore();
  final api = FakeApiAdapter();
  final dio = buildApiClient(
    config: _config,
    session: session,
    signal: SessionSignal(),
    debugLogging: false,
    adapter: api,
  );
  return (dio, api);
}

/// Fails the first [failures] requests with [cause], then answers 200.
FakeRoute _breaksThenAnswers(Object cause, {int failures = 1}) {
  var calls = 0;
  return (request) {
    calls++;
    if (calls <= failures) throw cause;
    return json(200, {
      'data': {'ok': true},
    });
  };
}

const _closed = HttpException(
  'Connection closed before full header was received',
);

void main() {
  test(
    'a read whose connection broke is sent once more and answered',
    () async {
      final (dio, api) = await _client();
      api.on('GET', '/constitution', _breaksThenAnswers(_closed));

      final response = await dio.get<Object?>('/constitution');

      expect(response.statusCode, 200);
      expect(api.count('GET', '/constitution'), 2);
      // the second attempt is a new request: its own id, and the bearer again
      expect(api.bearers('GET', '/constitution'), [
        'Bearer access-1',
        'Bearer access-1',
      ]);
    },
  );

  test('a reset socket counts as broken too', () async {
    final (dio, api) = await _client();
    api.on(
      'GET',
      '/constitution',
      _breaksThenAnswers(const SocketException('Connection reset by peer')),
    );

    expect((await dio.get<Object?>('/constitution')).statusCode, 200);
    expect(api.count('GET', '/constitution'), 2);
  });

  test('only once: a second break is reported, and as offline', () async {
    final (dio, api) = await _client();
    api.on('GET', '/constitution', _breaksThenAnswers(_closed, failures: 2));

    final error = await dio
        .get<Object?>('/constitution')
        .then<DioException?>(
          (_) => null,
          onError: (Object e) => e as DioException,
        );

    expect(api.count('GET', '/constitution'), 2);
    expect(error, isNotNull);
    expect(appErrorFor(error!), const AppError(AppErrorCode.offline));
  });

  test('a write is never repeated here', () async {
    final (dio, api) = await _client();
    api.on('POST', '/progress/events', _breaksThenAnswers(_closed));

    final error = await dio
        .post<Object?>('/progress/events', data: {'x': 1})
        .then<DioException?>(
          (_) => null,
          onError: (Object e) => e as DioException,
        );

    expect(api.count('POST', '/progress/events'), 1);
    expect(appErrorFor(error!), const AppError(AppErrorCode.offline));
  });

  test('an answer from the server is never retried', () async {
    final (dio, api) = await _client();
    api.on(
      'GET',
      '/constitution',
      (_) => json(503, envelope('UPSTREAM_UNAVAILABLE')),
    );

    await expectLater(
      dio.get<Object?>('/constitution'),
      throwsA(isA<DioException>()),
    );
    expect(api.count('GET', '/constitution'), 1);
  });

  test('the platform transport drops idle connections before the server '
      'does (its keep-alive is 5 s)', () {
    expect(idleTimeout, lessThan(const Duration(seconds: 5)));
    expect(platformTransport(), isA<IOHttpClientAdapter>());
    final client =
        (platformTransport() as IOHttpClientAdapter).createHttpClient!();
    addTearDown(client.close);
    expect(client.idleTimeout, idleTimeout);
  });
}
