// Host side of `flutter drive` for integration_test/: writes what the device test reported
// (observations and the scroll timeline summary) to build/device_report.json.

import 'dart:convert';
import 'dart:io';

// flutter_driver arrives with integration_test (both are Flutter SDK packages).
// ignore: depend_on_referenced_packages
import 'package:flutter_driver/flutter_driver.dart' as driver;
import 'package:integration_test/integration_test_driver.dart';

Future<void> main() => integrationDriver(
  responseDataCallback: (data) async {
    final out = <String, Object?>{...?data};
    final timeline = data?['articles_scroll'];
    if (timeline is Map<String, dynamic>) {
      final summary = driver.TimelineSummary.summarize(
        driver.Timeline.fromJson(timeline),
      );
      out['articles_scroll'] = {
        for (final key in [
          'average_frame_build_time_millis',
          '90th_percentile_frame_build_time_millis',
          'worst_frame_build_time_millis',
          'average_frame_rasterizer_time_millis',
          '90th_percentile_frame_rasterizer_time_millis',
          'worst_frame_rasterizer_time_millis',
          'missed_frame_build_budget_count',
          'missed_frame_rasterizer_budget_count',
          'frame_count',
        ])
          key: summary.summaryJson[key],
      };
    }
    File(
      'build/device_report.json',
    ).writeAsStringSync(const JsonEncoder.withIndent('  ').convert(out));
  },
);
