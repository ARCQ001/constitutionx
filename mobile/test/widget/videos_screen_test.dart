// Videos list — section 20.1 (REQ-VID-011): poster, title, duration, captions availability,
// progress and completed badge; a development fixture keeps its label. Transport scripted.

import 'package:constitutionx/core/routing/app_router.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

import '../support/fake_api_adapter.dart';
import '../support/fake_auth_app.dart';
import '../support/fake_token_store.dart';
import '../support/part_iii_api.dart';
import '../support/progress_fakes.dart';

Map<String, Object?> _video({required bool completed, String? label}) => {
  'id': 'v-1',
  'title': 'Fixture video',
  'description': 'Fixture description.',
  'topic': 'synthetic-fixture',
  'duration_seconds': 45,
  'has_captions': false,
  'renditions': ['360p', '720p'],
  'thumbnail_url': null,
  'progress': {
    'position_seconds': 20,
    'watched_seconds': completed ? 45 : 20,
    'max_position_seconds': 30,
    'completed': completed,
  },
  'label': label,
};

Future<FakeAuthApp> _open(WidgetTester tester, Object? data) async {
  final app = await FakeAuthApp.start(
    access: jwtFor('user-a'),
    overrides: noProgress,
  );
  app.api.on(
    'GET',
    '/videos',
    (_) => json(200, {'data': data, 'meta': <String, Object?>{}}),
  );
  await tester.pumpWidget(app.widget);
  await tester.pumpAndSettle();
  appRouter(tester).push(AppRoutes.videos);
  await tester.pumpAndSettle();
  return app;
}

void main() {
  testWidgets(
    'a video shows duration, captions state, progress and its label',
    (tester) async {
      await _open(tester, [
        _video(completed: false, label: 'Synthetic test video — fixture label'),
      ]);
      expect(find.text('Fixture video'), findsOneWidget);
      expect(find.text('0:45'), findsOneWidget);
      expect(find.text('No captions yet'), findsOneWidget);
      expect(find.text('Synthetic test video — fixture label'), findsOneWidget);
      expect(find.text('Completed'), findsNothing);
      final bar = tester.widget<LinearProgressIndicator>(
        find.byType(LinearProgressIndicator),
      );
      expect(bar.value, closeTo(20 / 45, 0.001));
    },
  );

  testWidgets('a completed video has the badge', (tester) async {
    await _open(tester, [_video(completed: true)]);
    expect(find.text('Completed'), findsOneWidget);
  });

  testWidgets('no servable video is an honest empty state', (tester) async {
    await _open(tester, <Object?>[]);
    expect(find.text('No videos yet'), findsOneWidget);
  });
}
