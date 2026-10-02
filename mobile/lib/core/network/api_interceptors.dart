/// Request identity and the debug log — REQ-FE-007; ADR 0011 (C2, Mobile).
///
/// Every request carries a fresh `X-Request-ID`: 32 lowercase hexadecimal
/// characters from a cryptographically secure source, which the API accepts
/// and echoes (C2), so a report can be matched to the server's log line.
///
/// The debug log is one line per attempt — method, path, status and latency —
/// and nothing else: never a header, a body, a query string or a token, in any
/// build (REQ-FE-007). Release builds do not install it at all.
library;

import 'dart:math';

import 'package:dio/dio.dart';

const requestIdHeader = 'X-Request-ID';

final _secure = Random.secure();

/// A new request id: 16 random bytes as 32 hexadecimal characters.
String newRequestId() => [
  for (var i = 0; i < 16; i++)
    _secure.nextInt(256).toRadixString(16).padLeft(2, '0'),
].join();

class RequestIdInterceptor extends Interceptor {
  const RequestIdInterceptor();

  @override
  void onRequest(RequestOptions options, RequestInterceptorHandler handler) {
    options.headers[requestIdHeader] = newRequestId();
    handler.next(options);
  }
}

typedef LogLine = void Function(String line);

class DebugLogInterceptor extends Interceptor {
  const DebugLogInterceptor(this._log);

  final LogLine _log;

  static const _started = 'cx_started';

  @override
  void onRequest(RequestOptions options, RequestInterceptorHandler handler) {
    options.extra[_started] = Stopwatch()..start();
    handler.next(options);
  }

  @override
  void onResponse(
    Response<Object?> response,
    ResponseInterceptorHandler handler,
  ) {
    _write(response.requestOptions, response.statusCode);
    handler.next(response);
  }

  @override
  void onError(DioException err, ErrorInterceptorHandler handler) {
    _write(err.requestOptions, err.response?.statusCode);
    handler.next(err);
  }

  void _write(RequestOptions options, int? status) {
    final started = options.extra[_started];
    final latency = started is Stopwatch
        ? '${started.elapsedMilliseconds}ms'
        : '-';
    _log('${options.method} ${options.uri.path} ${status ?? '-'} $latency');
  }
}
