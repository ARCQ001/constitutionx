/// The API client — section 8.1 (Dio), REQ-FE-001, REQ-FE-010; ADR 0011
/// (Mobile, C10); Stage 9 decision S9-D11.
///
/// One Dio for the API at `AppConfig.apiBaseUrl + '/api/v1'`, with a 10 s
/// connect and a 20 s receive timeout. Its interceptors run in this order: the
/// request id, the debug log (debug builds only), one more attempt for a read
/// whose connection broke, then bearer authentication with refresh-once. The
/// refresh call uses a second Dio that has no auth interceptor. Every request
/// takes an optional `CancelToken`, so a screen can cancel what it started when
/// it is disposed (REQ-FE-010).
///
/// Idle connections are dropped after [idleTimeout], shorter than the API
/// server's keep-alive (5 s), so the client does not reuse a connection the
/// server has already closed (1 Nov 2026: Learn showed its offline copy while
/// online through `adb reverse`).
///
/// [appConfigProvider] has no value until `main.dart` overrides it with the
/// configuration it already reads (next stage); read before that, it fails
/// loudly rather than reaching a wrong host.
library;

import 'dart:io';

import 'package:dio/dio.dart';
import 'package:dio/io.dart';
import 'package:flutter/foundation.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../config/app_config.dart';
import '../security/session_signal.dart';
import '../security/token_store.dart';
import 'api_interceptors.dart';
import 'auth_interceptor.dart';
import 'token_refresher.dart';
import 'transport_retry_interceptor.dart';

const connectTimeout = Duration(seconds: 10);
const receiveTimeout = Duration(seconds: 20);
const idleTimeout = Duration(seconds: 3);

/// The platform transport, keeping an idle connection no longer than [idleTimeout].
HttpClientAdapter platformTransport() => IOHttpClientAdapter(
  createHttpClient: () => HttpClient()..idleTimeout = idleTimeout,
);

final appConfigProvider = Provider<AppConfig>(
  (ref) => throw StateError('appConfigProvider has not been overridden'),
);

final apiClientProvider = Provider<Dio>((ref) {
  final dio = buildApiClient(
    config: ref.watch(appConfigProvider),
    session: ref.watch(activeSessionProvider),
    signal: ref.watch(sessionSignalProvider),
  );
  ref.onDispose(dio.close);
  return dio;
});

/// The client [apiClientProvider] serves. [debugLogging] defaults to every
/// build but release; [adapter] replaces the transport (tests).
Dio buildApiClient({
  required AppConfig config,
  required ActiveSession session,
  required SessionSignal signal,
  bool debugLogging = !kReleaseMode,
  LogLine? log,
  HttpClientAdapter? adapter,
  DateTime Function()? clock,
}) {
  final options = BaseOptions(
    baseUrl: '${config.apiBaseUrl}/api/v1',
    connectTimeout: connectTimeout,
    receiveTimeout: receiveTimeout,
    contentType: Headers.jsonContentType,
    responseType: ResponseType.json,
  );
  List<Interceptor> common() => [
    const RequestIdInterceptor(),
    if (debugLogging) DebugLogInterceptor(log ?? (line) => debugPrint(line)),
  ];

  final refreshing = Dio(options)..interceptors.addAll(common());
  final dio = Dio(options)..interceptors.addAll(common());
  dio.interceptors.add(
    TransportRetryInterceptor(retry: (request) => dio.fetch<Object?>(request)),
  );
  dio.interceptors.add(
    AuthInterceptor(
      session: session,
      refresher: TokenRefresher(
        dio: refreshing,
        session: session,
        signal: signal,
        clock: clock,
      ),
      retry: (request) => dio.fetch<Object?>(request),
    ),
  );
  refreshing.httpClientAdapter = adapter ?? platformTransport();
  dio.httpClientAdapter = adapter ?? platformTransport();
  return dio;
}
