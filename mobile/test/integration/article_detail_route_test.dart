// The Article route — REQ-FE-009, REQ-UIX-005, REQ-FE-010; ADR 0011 (the
// guard); ADR 0012 (mobile contract); ADR 0007.
//
// The whole app over a scripted API: startup, the guard, the real repository
// and the screens. A row opens /articles/:id with the bearer, Back returns to
// the list as it was left (state and scroll position, no reload), leaving
// cancels the request still in flight, a deep link opens the Article over the
// list when signed in and leads to sign-in when not, and an Article that is
// not served offers "Back to Articles".

import 'dart:async';

import 'package:constitutionx/features/articles/data/articles_remote_data_source.dart';
import 'package:constitutionx/features/articles/presentation/article_detail_screen.dart';
import 'package:constitutionx/features/articles/presentation/articles_screen.dart';
import 'package:constitutionx/features/auth/presentation/sign_in_screen.dart';
import 'package:constitutionx/shared/components/app_button.dart';
import 'package:dio/dio.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:go_router/go_router.dart';

import '../support/fake_api_adapter.dart';
import '../support/fake_auth_app.dart';

String _id(int n) => 'fixture-$n';

Map<String, Object?> _item(int n) => {
  'id': _id(n),
  'number': '${100 + n}',
  'part': 'III',
  'chapter': null,
  'title': 'Fixture article $n',
  'verification_status': 'verified',
  'reviewed_at': '2026-10-04T09:54:03Z',
  'source_id': 'fixture-source',
};

/// One page of 20 fixture Articles, and no more.
Map<String, Object?> get _page => {
  'data': [for (var n = 0; n < 20; n++) _item(n)],
  'meta': {'page': 1, 'page_size': 20, 'total': 20, 'has_next': false},
};

Map<String, Object?> _detail(int n) => {
  'data': {
    ..._item(n),
    'official_text': '${100 + n}. Fixture heading $n.—Fixture text.',
    'simplified_explanation': null,
    'key_points': null,
    'supersedes_id': null,
    'superseded_by_id': null,
    'created_at': '2026-10-04T09:00:00Z',
    'updated_at': '2026-10-04T09:54:03Z',
    'source': {
      'id': 'fixture-source',
      'authority': 'Fixture authority',
      'document': 'Fixture document',
      'source_type': 'constitution',
      'version': '2026-05-01',
      'effective_date': '2026-05-01',
    },
  },
  'meta': <String, Object?>{},
};

/// The app, signed in unless [signedIn] is false, with the list scripted.
Future<FakeAuthApp> _run(WidgetTester tester, {bool signedIn = true}) async {
  final app = await FakeAuthApp.start(signedIn: signedIn);
  app.api.on('GET', articlesPath, (_) => json(200, _page));
  await tester.pumpWidget(app.widget);
  await tester.pumpAndSettle();
  return app;
}

GoRouter _router(WidgetTester tester) =>
    tester.widget<MaterialApp>(find.byType(MaterialApp)).routerConfig!
        as GoRouter;

ScrollPosition _listPosition(WidgetTester tester) => tester
    .state<ScrollableState>(
      find.descendant(
        of: find.byType(ArticlesScreen),
        matching: find.byType(Scrollable),
      ),
    )
    .position;

/// Scrolls the list a little, then opens the first row on screen; returns
/// that row's Article number and the scroll offset it was opened from.
Future<(int, double)> _openFromList(WidgetTester tester) async {
  _listPosition(tester).jumpTo(300);
  await tester.pump();
  final row = find.byType(ArticleListItem).hitTestable().first;
  final n = int.parse(tester.widget<ArticleListItem>(row).article.number) - 100;
  final offset = _listPosition(tester).pixels;
  await tester.tap(row);
  return (n, offset);
}

void main() {
  testWidgets('a row opens its Article with the bearer; Back returns to the '
      'list as it was left, with no reload', (tester) async {
    final app = await _run(tester);
    for (var n = 0; n < 20; n++) {
      app.api.on(
        'GET',
        '$articlesPath/${_id(n)}',
        (_) => json(200, _detail(n)),
      );
    }

    final (n, offset) = await _openFromList(tester);
    await tester.pumpAndSettle();

    expect(find.byType(ArticleDetailScreen), findsOneWidget);
    expect(find.text('Fixture article $n'), findsOneWidget);
    expect(
      find.text('${100 + n}. Fixture heading $n.—Fixture text.'),
      findsOneWidget,
    );
    expect(app.api.bearers('GET', '$articlesPath/${_id(n)}'), [
      'Bearer access-1',
    ]);

    await tester.pageBack();
    await tester.pumpAndSettle();

    expect(find.byType(ArticleDetailScreen), findsNothing);
    expect(find.byType(ArticlesScreen), findsOneWidget);
    expect(_listPosition(tester).pixels, offset);
    expect(app.api.count('GET', articlesPath), 1); // the list kept its state
  });

  testWidgets('leaving while the Article loads cancels its request', (
    tester,
  ) async {
    final app = await _run(tester);
    final held = Completer<ResponseBody>();
    for (var n = 0; n < 20; n++) {
      app.api.on('GET', '$articlesPath/${_id(n)}', (_) => held.future);
    }

    final (n, _) = await _openFromList(tester);
    // Frames until the pushed route's post-frame callback has sent the
    // request through Dio's zero-delay steps; the cap is a guard, not an
    // expectation.
    final path = '$articlesPath/${_id(n)}';
    for (
      var frame = 0;
      frame < 10 && app.api.count('GET', path) == 0;
      frame++
    ) {
      await tester.pump(Duration.zero);
    }
    final request = app.api.requests.last;
    expect(request.path, path);

    await tester.pump(const Duration(seconds: 1)); // the transition ends
    await tester.pageBack();
    await tester.pump();
    await tester.pump(const Duration(seconds: 1));

    expect(request.cancelToken!.isCancelled, isTrue);
    expect(find.byType(ArticleDetailScreen), findsNothing);
    expect(tester.takeException(), isNull);
  });

  testWidgets('signed in, a deep link opens the Article over the list, and '
      'Back returns to the list', (tester) async {
    final app = await _run(tester);
    app.api.on('GET', '$articlesPath/${_id(7)}', (_) => json(200, _detail(7)));

    _router(tester).go('/articles/${_id(7)}');
    await tester.pumpAndSettle();

    expect(find.text('Fixture article 7'), findsOneWidget);
    await tester.pageBack();
    await tester.pumpAndSettle();
    expect(find.byType(ArticlesScreen), findsOneWidget);
  });

  testWidgets('signed out, a deep link leads to sign-in and fetches nothing '
      '(ADR 0011)', (tester) async {
    final app = await _run(tester, signedIn: false);

    _router(tester).go('/articles/${_id(7)}');
    await tester.pumpAndSettle();

    expect(find.byType(SignInScreen), findsOneWidget);
    expect(find.byType(ArticleDetailScreen), findsNothing);
    expect(app.api.requests, isEmpty);
  });

  testWidgets('an Article the server does not serve offers "Back to '
      'Articles", which returns to the list as it was left (ADR 0007)', (
    tester,
  ) async {
    final app = await _run(tester);
    for (var n = 0; n < 20; n++) {
      app.api.on(
        'GET',
        '$articlesPath/${_id(n)}',
        (_) => json(404, envelope('ARTICLE_NOT_FOUND')),
      );
    }

    final (_, offset) = await _openFromList(tester);
    await tester.pumpAndSettle();
    expect(find.widgetWithText(AppButton, 'Try again'), findsNothing);
    await tester.tap(find.widgetWithText(AppButton, 'Back to Articles'));
    await tester.pumpAndSettle();

    expect(find.byType(ArticleDetailScreen), findsNothing);
    expect(_listPosition(tester).pixels, offset);
    expect(app.api.count('GET', articlesPath), 1);
  });
}
