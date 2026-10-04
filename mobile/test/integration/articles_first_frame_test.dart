// The first Articles frame after sign-in — ADR 0008 (section 30.1, "skeleton
// immediately"), REQ-UIX-008, REQ-FE-003; ADR 0006 (the repository seam).
//
// The whole app runs over a scripted API and an in-memory store, as in the
// auth flow test: startup, the redirect guard, the screens and the network
// layer are real. After "Sign in" the test steps one frame at a time, with no
// time passing, until Articles is onstage, and then looks at that first
// onstage frame through what a widget test can observe: what the screen
// renders and the controller's state.
//
// The first test holds the repository's answer, as a remote source takes time
// to answer: that frame must already show the skeleton, which must then give
// way to the content. The second keeps the repository the app binds today,
// which answers at once: that frame must show content, never a blank body.

import 'dart:async';

import 'package:constitutionx/features/articles/application/articles_controller.dart';
import 'package:constitutionx/features/articles/application/articles_list.dart';
import 'package:constitutionx/features/articles/domain/article_repository.dart';
import 'package:constitutionx/features/articles/domain/article_detail.dart';
import 'package:constitutionx/features/articles/domain/article_page.dart';
import 'package:constitutionx/core/errors/app_error.dart';
import 'package:dio/dio.dart';
import 'package:constitutionx/features/articles/domain/article_summary.dart';
import 'package:constitutionx/features/articles/presentation/articles_screen.dart';
import 'package:constitutionx/main.dart';
import 'package:constitutionx/shared/components/app_button.dart';
import 'package:constitutionx/shared/components/app_empty_state.dart';
import 'package:constitutionx/shared/components/app_error_state.dart';
import 'package:constitutionx/shared/components/app_skeleton.dart';
import 'package:constitutionx/shared/models/view_state.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';

import '../support/fake_api_adapter.dart';
import '../support/fake_auth_app.dart';

/// A guard against a sign-in that never reaches Articles, not an expectation:
/// how many frames that takes is not asserted.
const _frameCap = 50;

/// Only an onstage screen is found: offstage widgets are skipped by default.
final _articles = find.byType(ArticlesScreen);

/// [matching] inside the onstage Articles screen.
Finder _inArticles(Finder matching) =>
    find.descendant(of: _articles, matching: matching);

/// The states the Articles body can legitimately show, by name.
final _contentStates = <String, Finder>{
  'skeleton': _inArticles(find.byType(AppListItemSkeleton)),
  'empty state': _inArticles(find.byType(AppEmptyState)),
  'article list': _inArticles(find.byType(ArticleListItem)),
  'error state': _inArticles(find.byType(AppErrorState)),
};

List<String> _shownStates() => [
  for (final MapEntry(:key, :value) in _contentStates.entries)
    if (value.evaluate().isNotEmpty) key,
];

/// A repository whose answer the test releases, so Loading lasts as long as the
/// test chooses, as a remote source's would.
class _HeldRepository implements ArticleRepository {
  final answer = Completer<List<ArticleSummary>>();
  var fetches = 0;

  @override
  Future<ArticlePage> fetchArticles({
    int page = 1,
    int pageSize = 20,
    CancelToken? cancelToken,
  }) async {
    fetches++;
    final items = await answer.future;
    return ArticlePage(
      items: items,
      page: page,
      pageSize: pageSize,
      total: items.length,
      hasNext: false,
    );
  }

  @override
  Future<ArticleDetail> fetchArticle(String id, {CancelToken? cancelToken}) =>
      throw const AppError(AppErrorCode.notFound);
}

/// Starts [app] signed out, signs in with a scripted success, then steps one
/// frame at a time until Articles is onstage.
Future<void> _signInUntilArticlesOnstage(
  WidgetTester tester,
  FakeAuthApp app,
) async {
  app.api.on('POST', '/auth/login', (_) => json(200, tokenPair('a-2', 'r-2')));
  await tester.pumpWidget(app.widget);
  await tester.pumpAndSettle();
  await tester.enterText(find.byType(TextField).at(0), 'a@example.test');
  await tester.enterText(find.byType(TextField).at(1), 'pw');
  await tester.tap(find.widgetWithText(AppButton, 'Sign in'));

  for (var frame = 0; frame < _frameCap; frame++) {
    await tester.pump(Duration.zero);
    if (_articles.evaluate().isNotEmpty) return;
  }
  fail('Articles never came onstage within $_frameCap frames of signing in.');
}

ArticlesState _articlesState(WidgetTester tester) => ProviderScope.containerOf(
  tester.element(find.byType(ConstitutionXApp)),
).read(articlesControllerProvider);

void main() {
  testWidgets('while the Articles load is in flight, the first onstage frame '
      'after sign-in already shows the skeleton, which then gives way to the '
      'content (ADR 0008; REQ-UIX-008)', (tester) async {
    final repository = _HeldRepository();
    final app = await FakeAuthApp.start(
      signedIn: false,
      overrides: [articleRepositoryProvider.overrideWithValue(repository)],
    );

    await _signInUntilArticlesOnstage(tester, app);

    expect(_articles, findsOneWidget);
    expect(_articlesState(tester), isA<ViewLoading<ArticleList>>());
    expect(_inArticles(find.byType(AppListItemSkeleton)), findsWidgets);
    expect(_inArticles(find.text('No Articles yet')), findsNothing);
    expect(repository.fetches, 1);

    repository.answer.complete(const <ArticleSummary>[]);
    await tester.pump(Duration.zero);

    expect(_inArticles(find.byType(AppListItemSkeleton)), findsNothing);
    expect(_inArticles(find.text('No Articles yet')), findsOneWidget);

    // The skeleton has gone, so its shimmer no longer keeps frames coming.
    await tester.pumpAndSettle();
  });

  testWidgets('with the repository the app binds today, which answers at once, '
      'the first onstage frame after sign-in shows content, never a blank '
      'body (ADR 0008; ADR 0006)', (tester) async {
    final app = await FakeAuthApp.start(signedIn: false);

    await _signInUntilArticlesOnstage(tester, app);

    expect(_articles, findsOneWidget);
    expect(
      _shownStates(),
      isNotEmpty,
      reason:
          'The first onstage Articles frame rendered none of the content '
          'states: its body was blank.',
    );
    // The bound repository returns no Articles, before any frame could show
    // the loading state.
    expect(_shownStates(), ['empty state']);
    expect(_articlesState(tester), isA<ViewEmpty<ArticleList>>());

    await tester.pumpAndSettle();
  });
}
