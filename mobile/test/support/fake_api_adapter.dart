// A scripted API for Dio tests: no network and no timers.
//
// Each route answers through a handler the test sets. A handler may return a
// Completer's future, so the test decides exactly when an answer arrives, and
// `arrival` resolves when a given route is requested, so a test can wait for a
// request to happen instead of sleeping. Every request is recorded, with the
// bearer token it carried; `log` (shared with a fake store) records the order
// of requests and storage writes.

import 'dart:async';
import 'dart:convert';
import 'dart:typed_data';

import 'package:dio/dio.dart';

typedef FakeRoute = FutureOr<ResponseBody> Function(RequestOptions request);

class FakeApiAdapter implements HttpClientAdapter {
  FakeApiAdapter([this.log]);

  final List<String>? log;
  final requests = <RequestOptions>[];
  final _routes = <String, FakeRoute>{};
  final _arrivals = <String, Completer<RequestOptions>>{};

  /// Answers [method] [path] with [route] from now on.
  void on(String method, String path, FakeRoute route) =>
      _routes['$method $path'] = route;

  /// Resolves when the next request for [method] [path] arrives.
  Future<RequestOptions> arrival(String method, String path) =>
      (_arrivals['$method $path'] = Completer<RequestOptions>()).future;

  int count(String method, String path) =>
      requests.where((r) => '${r.method} ${r.path}' == '$method $path').length;

  /// The `Authorization` value each [method] [path] request carried, in order.
  List<Object?> bearers(String method, String path) => [
    for (final r in requests)
      if ('${r.method} ${r.path}' == '$method $path')
        r.headers['Authorization'],
  ];

  @override
  Future<ResponseBody> fetch(
    RequestOptions options,
    Stream<Uint8List>? requestStream,
    Future<void>? cancelFuture,
  ) async {
    final key = '${options.method} ${options.path}';
    requests.add(options);
    log?.add('$key ${options.headers['Authorization'] ?? 'no bearer'}');
    _arrivals.remove(key)?.complete(options);
    final route = _routes[key];
    return route == null
        ? json(404, envelope('RESOURCE_NOT_FOUND'))
        : route(options);
  }

  @override
  void close({bool force = false}) {}
}

ResponseBody json(int status, Object? body) => ResponseBody.fromString(
  jsonEncode(body),
  status,
  headers: {
    Headers.contentTypeHeader: [Headers.jsonContentType],
  },
);

/// A section 9.2 error envelope carrying [code].
Map<String, Object?> envelope(String code) => {
  'error': {
    'code': code,
    'message': 'fixture',
    'request_id': 'fixture',
    'details': <Object?>[],
  },
};

/// A `TokenPair` success envelope (ADR 0011, K1).
Map<String, Object?> tokenPair(String access, String refresh) => {
  'data': {
    'token_type': 'Bearer',
    'access_token': access,
    'expires_in': 900,
    'refresh_token': refresh,
    'refresh_expires_in': 2591999,
  },
  'meta': <String, Object?>{},
};

/// A `GET /articles` envelope with no Articles: a server with nothing verified
/// yet (section 9.4 page meta).
const Map<String, Object?> noArticlesPage = {
  'data': <Object?>[],
  'meta': {'page': 1, 'page_size': 20, 'total': 0, 'has_next': false},
};

/// A request whose connection never reached the server.
Never offline(RequestOptions request) => throw DioException.connectionError(
  requestOptions: request,
  reason: 'offline',
);
