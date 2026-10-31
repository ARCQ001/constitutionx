// Server-aligned progress stamps: the phone's clock is corrected from the HTTP Date header,
// small jitter is ignored, and stamps strictly increase (owner instruction 2026-10-19).

import 'dart:io';

import 'package:constitutionx/features/visual_learning/data/server_clock.dart';
import 'package:flutter_test/flutter_test.dart';

void main() {
  final server = DateTime.utc(2026, 10, 19, 10, 0, 0);

  test('a phone 10 minutes fast is corrected to server time', () {
    var local = server.add(const Duration(minutes: 10));
    final clock = ServerClock(local: () => local)
      ..observe(HttpDate.format(server));
    expect(
      clock.stamp().difference(server).inSeconds.abs(),
      lessThanOrEqualTo(1),
    );
    local = local.add(const Duration(seconds: 5));
    expect(clock.stamp().difference(server).inSeconds, inInclusiveRange(4, 6));
  });

  test('one-second header jitter does not move the offset', () {
    var local = server;
    final clock = ServerClock(local: () => local)
      ..observe(HttpDate.format(server.add(const Duration(seconds: 1))));
    expect(clock.offset, Duration.zero);
    local = server.add(const Duration(seconds: 3));
    clock.observe(HttpDate.format(server.add(const Duration(seconds: 6))));
    expect(clock.offset, const Duration(seconds: 3));
  });

  test(
    'stamps never repeat or go backwards, even if the offset jumps back',
    () {
      final local = server;
      final clock = ServerClock(local: () => local)
        ..observe(HttpDate.format(server.add(const Duration(seconds: 30))));
      final first = clock.stamp();
      clock.observe(HttpDate.format(server)); // offset back by 30 s
      final second = clock.stamp();
      final third = clock.stamp();
      expect(second.isAfter(first), isTrue);
      expect(third.isAfter(second), isTrue);
      expect(first.isUtc && second.isUtc, isTrue);
    },
  );

  test('a missing or malformed header changes nothing', () {
    final clock = ServerClock(local: () => server)
      ..observe(null)
      ..observe('not a date');
    expect(clock.offset, Duration.zero);
  });
}
