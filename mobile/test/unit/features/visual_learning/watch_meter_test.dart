// Watch-progress accounting — REQ-VID-013 (report every 10 s of playback) and REQ-VID-015
// (completion follows watched time, so a seek is never counted as watching).

import 'package:constitutionx/features/visual_learning/application/video_controllers.dart';
import 'package:flutter_test/flutter_test.dart';

Duration s(double seconds) => Duration(milliseconds: (seconds * 1000).round());

void main() {
  test('normal playback accrues; a report is due after 10 s', () {
    final meter = WatchMeter()..tick(s(0), playing: true);
    var due = false;
    for (var t = 0.5; t <= 10.0; t += 0.5) {
      due = meter.tick(s(t), playing: true);
    }
    expect(due, isTrue);
    expect(meter.take(), 10);
    expect(meter.tick(s(10.5), playing: true), isFalse); // the window restarted
  });

  test('a seek forward or back is not watching', () {
    final meter = WatchMeter()
      ..tick(s(0), playing: true)
      ..tick(s(1), playing: true)
      ..tick(s(30), playing: true) // jumped
      ..tick(s(31), playing: true)
      ..tick(s(5), playing: true); // jumped back
    expect(meter.take(), 2);
  });

  test('paused time and explicit jumps are not counted', () {
    final meter = WatchMeter()
      ..tick(s(0), playing: true)
      ..tick(s(1), playing: false)
      ..jumpTo(s(20))
      ..tick(s(21), playing: true);
    expect(meter.take(), 1);
  });

  test('a failed report puts its seconds back', () {
    final meter = WatchMeter()
      ..tick(s(0), playing: true)
      ..tick(s(1.5), playing: true)
      ..tick(s(3), playing: true);
    final sent = meter.take();
    expect(sent, 3);
    meter.restore(sent);
    expect(meter.take(), 3);
  });
}
