/// Server-aligned timestamps for progress reports (REQ-VID-014; owner instruction 2026-10-19).
///
/// The phone's clock may be wrong. Each API response's HTTP `Date` header gives the server's
/// time; the offset is updated only when it moves by more than [tolerance] (the header has
/// one-second resolution, so smaller changes are noise). Stamps never go backwards: each is at
/// least one millisecond after the previous, so two reports are never equal or reordered by an
/// offset update. The server still bounds every stamp — this only makes honest clients agree
/// with it.
library;

import 'dart:io';

class ServerClock {
  ServerClock({DateTime Function()? local}) : _local = local ?? DateTime.now;

  static const tolerance = Duration(seconds: 2);

  final DateTime Function() _local;
  Duration _offset = Duration.zero;
  DateTime? _last;

  Duration get offset => _offset;

  /// Learn from a response's `Date` header (ignored if missing or unparsable).
  void observe(String? dateHeader, {DateTime? receivedAt}) {
    if (dateHeader == null) return;
    final DateTime server;
    try {
      server = HttpDate.parse(dateHeader);
    } on HttpException {
      return;
    } on FormatException {
      return;
    }
    final measured = server.difference((receivedAt ?? _local()).toUtc());
    if ((measured - _offset).abs() > tolerance) _offset = measured;
  }

  /// A UTC stamp aligned to the server, strictly after the previous one.
  DateTime stamp() {
    var at = _local().toUtc().add(_offset);
    final last = _last;
    if (last != null && !at.isAfter(last)) {
      at = last.add(const Duration(milliseconds: 1));
    }
    return _last = at;
  }
}
