// "Download my data" — REQ-ACC-008 (spec v3.5 C9; owner decision 2026-10-19). The export is
// fetched from the API and handed to the platform saver as a dated JSON file; a second export
// within a day is the once-a-day message. Transport and saver scripted.

import 'dart:convert';
import 'dart:typed_data';

import 'package:constitutionx/features/profile/data/account_export.dart';
import 'package:constitutionx/shared/components/app_button.dart';
import 'package:dio/dio.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

import '../support/fake_api_adapter.dart';
import '../support/fake_auth_app.dart';
import '../support/learn_api.dart';
import '../support/part_iii_api.dart';

final _saved = <(String, Uint8List, String)>[];

Future<FakeAuthApp> _start(WidgetTester tester) async {
  tester.view
    ..physicalSize = const Size(1080, 3200)
    ..devicePixelRatio = 2;
  addTearDown(tester.view.reset);
  _saved.clear();
  final app = await FakeAuthApp.start(
    overrides: [
      saveDownloadProvider.overrideWithValue((name, bytes, mime) async {
        _saved.add((name, bytes, mime));
        return 'Download/$name';
      }),
    ],
  );
  scriptPartIII(app.api);
  scriptLearn(app.api);
  app.api.on(
    'GET',
    '/auth/me',
    (_) => json(200, {
      'data': {
        'id': 'fixture-user',
        'email': 'reader@example.test',
        'display_name': 'Fixture Reader',
        'timezone_offset_minutes': 330,
        'created_at': '2026-10-01T12:00:00Z',
      },
      'meta': <String, Object?>{},
    }),
  );
  await tester.pumpWidget(app.widget);
  await tester.pumpAndSettle();
  final profile = find.text('Profile').last;
  await tester.ensureVisible(profile);
  await tester.tap(profile);
  await tester.pumpAndSettle();
  return app;
}

Future<void> _download(WidgetTester tester) async {
  final button = find.widgetWithText(AppButton, 'Download my data');
  await tester.ensureVisible(button);
  await tester.tap(button);
  await tester.pumpAndSettle();
}

void main() {
  testWidgets(
    'the export is saved as a dated JSON file and the user is told where',
    (tester) async {
      final app = await _start(tester);
      app.api.on(
        'GET',
        '/auth/me/export',
        (_) => json(200, {
          'data': {
            'profile': {'email': 'reader@example.test'},
            'ai_teacher': {'threads': <Object?>[], 'documents': <Object?>[]},
          },
          'meta': <String, Object?>{},
        }),
      );
      await _download(tester);
      expect(_saved, hasLength(1));
      final (name, bytes, mime) = _saved.single;
      expect(
        name,
        matches(RegExp(r'^constitutionx-my-data-\d{4}-\d{2}-\d{2}\.json$')),
      );
      expect(mime, 'application/json');
      final saved = jsonDecode(utf8.decode(bytes)) as Map<String, Object?>;
      expect((saved['profile']! as Map)['email'], 'reader@example.test');
      expect(
        find.textContaining('Your data was saved to Download/'),
        findsOneWidget,
      );
    },
  );

  testWidgets('a second export the same day explains the daily limit', (
    tester,
  ) async {
    final app = await _start(tester);
    app.api.on(
      'GET',
      '/auth/me/export',
      (_) => ResponseBody.fromString(
        jsonEncode(envelope('RATE_LIMITED')),
        429,
        headers: {
          Headers.contentTypeHeader: [Headers.jsonContentType],
          'retry-after': ['3600'],
        },
      ),
    );
    await _download(tester);
    expect(_saved, isEmpty);
    expect(
      find.text(
        'You can download your data once a day. Please try again tomorrow.',
      ),
      findsOneWidget,
    );
  });
}
