/// The server's `Retry-After` on a 429 — section 9.6 (rate limits).
///
/// Both write paths (progress events and quiz attempts) honour it, and no
/// manual action ("Sync now", "Send again") may send before it has passed.
library;

import 'package:dio/dio.dart';

/// Used when a 429 carries no usable `Retry-After`.
const defaultRetryAfter = Duration(seconds: 60);

/// The `Retry-After` delay of a 429, in whole seconds, if it has a usable one.
Duration? retryAfterOf(Response<Object?>? response) {
  final value = response?.headers.value('retry-after');
  final seconds = value == null ? null : int.tryParse(value.trim());
  return seconds == null || seconds < 0 ? null : Duration(seconds: seconds);
}
