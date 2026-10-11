// Articles list paging on screen — REQ-PERF-003, REQ-PERF-002, REQ-UIX-008,
// REQ-ERR-003; section 30.2 (rebuild scope); ADR 0012 (mobile contract).
//
// The next page is asked for at about 70% scroll depth, never twice and never
// past has_next; while it loads, one skeleton row follows the list; a failure
// keeps every row and offers an inline action; appending a page leaves the
// rows already shown untouched. Animations are off, which is also the reduced
// motion path the skeleton honours (REQ-A11Y-007).

import 'package:constitutionx/core/errors/app_error.dart';
import 'package:constitutionx/core/theme/app_theme.dart';
import 'package:constitutionx/features/articles/application/articles_controller.dart';
import 'package:constitutionx/features/articles/presentation/articles_screen.dart';
import 'package:constitutionx/shared/components/app_button.dart';
import 'package:constitutionx/shared/components/app_skeleton.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';

import '../support/paged_article_repository.dart';

final _loadingMore = find.bySemanticsLabel('Loading more Articles');
final _tryAgain = find.widgetWithText(AppButton, 'Try again');

/// The screen over [repository], with its first page asked for.
Future<void> _pump(
  WidgetTester tester,
  PagedArticleRepository repository,
) async {
  await tester.pumpWidget(
    ProviderScope(
      overrides: [articleRepositoryProvider.overrideWithValue(repository)],
      child: MaterialApp(
        theme: AppTheme.light(),
        home: const MediaQuery(
          data: MediaQueryData(disableAnimations: true),
          child: ArticlesScreen(),
        ),
      ),
    ),
  );
  await tester.pump(); // the post-frame callback that starts the load
}

/// Answers the latest fetch, then lets the list lay out and check its depth.
Future<void> _answer(
  WidgetTester tester,
  PagedArticleRepository repository,
  int count, {
  required bool hasNext,
}) async {
  repository.fetches.last.succeed(count, hasNext: hasNext);
  await tester.pumpAndSettle();
}

ScrollPosition _position(WidgetTester tester) =>
    tester.state<ScrollableState>(find.byType(Scrollable)).position;

/// Scrolls the list to [depth] of its scrollable extent.
Future<void> _scrollTo(WidgetTester tester, double depth) async {
  final position = _position(tester);
  position.jumpTo(position.maxScrollExtent * depth);
  await tester.pump();
}

void main() {
  testWidgets('the first page fills the list with no footer while more is '
      'not yet needed', (tester) async {
    final repository = PagedArticleRepository();
    await _pump(tester, repository);
    await _answer(tester, repository, 20, hasNext: true);

    expect(repository.pages, [1]);
    expect(find.text('Fixture article 1.0'), findsOneWidget);
    expect(_position(tester).maxScrollExtent, greaterThan(0));
    expect(_loadingMore, findsNothing);
    expect(_tryAgain, findsNothing);
  });

  testWidgets('the next page is asked for at 70% scroll depth, not before '
      '(REQ-PERF-003)', (tester) async {
    expect(nextPageDepth, 0.7);
    final repository = PagedArticleRepository();
    await _pump(tester, repository);
    await _answer(tester, repository, 20, hasNext: true);

    await _scrollTo(tester, 0.65);
    expect(repository.pages, [1]);

    await _scrollTo(tester, 0.7);
    expect(repository.pages, [1, 2]);
  });

  testWidgets('while the page loads, one skeleton row follows the list; then '
      'its Articles are appended (REQ-UIX-008)', (tester) async {
    final handle = tester.ensureSemantics();
    final repository = PagedArticleRepository();
    await _pump(tester, repository);
    await _answer(tester, repository, 20, hasNext: true);

    await _scrollTo(tester, 1);
    await tester.pump();
    expect(_loadingMore, findsOneWidget);
    expect(find.byType(AppListItemSkeleton), findsOneWidget);
    expect(find.byType(CircularProgressIndicator), findsNothing);

    await _answer(tester, repository, 5, hasNext: false);
    await _scrollTo(tester, 1);
    expect(_loadingMore, findsNothing);
    expect(find.text('Fixture article 2.4'), findsOneWidget);
    handle.dispose();
  });

  testWidgets('scrolling on while a page is in flight asks for nothing more', (
    tester,
  ) async {
    final repository = PagedArticleRepository();
    await _pump(tester, repository);
    await _answer(tester, repository, 20, hasNext: true);

    await _scrollTo(tester, 0.75);
    await _scrollTo(tester, 0.9);
    await _scrollTo(tester, 1);
    await tester.pump();

    expect(repository.pages, [1, 2]);
  });

  testWidgets('once has_next is false, the end of the list asks for nothing', (
    tester,
  ) async {
    final repository = PagedArticleRepository();
    await _pump(tester, repository);
    await _answer(tester, repository, 20, hasNext: false);

    await _scrollTo(tester, 1);
    await tester.pumpAndSettle();

    expect(repository.pages, [1]);
    expect(_loadingMore, findsNothing);
  });

  testWidgets('a list too short to scroll still asks for the next page', (
    tester,
  ) async {
    final repository = PagedArticleRepository();
    await _pump(tester, repository);
    await _answer(tester, repository, 3, hasNext: true);

    expect(repository.pages, [1, 2]);
    await _answer(tester, repository, 2, hasNext: false);
    expect(repository.pages, [1, 2]);
    expect(find.text('Fixture article 2.1'), findsOneWidget);
  });

  testWidgets('a failed page keeps every row and offers "Try again" inline, '
      'which loads it (REQ-ERR-003)', (tester) async {
    final repository = PagedArticleRepository();
    await _pump(tester, repository);
    await _answer(tester, repository, 20, hasNext: true);
    await _scrollTo(tester, 0.7);

    repository.fetches.last.fail(AppErrorCode.offline);
    await tester.pumpAndSettle();
    await _scrollTo(tester, 1);
    await tester.pumpAndSettle();
    // The rows loaded so far stay, and the message says so (interim
    // offline wording: no offline cache exists yet).
    expect(
      find.text(AppErrorCode.offline.messageKeepingContent),
      findsOneWidget,
    );
    expect(find.textContaining('saved content'), findsNothing);
    expect(_tryAgain, findsOneWidget);
    expect(repository.pages, [1, 2]); // a failure is not retried by itself
    _position(tester).jumpTo(0);
    await tester.pump();
    expect(find.text('Fixture article 1.0'), findsOneWidget);

    await _scrollTo(tester, 1);
    // The kept-content message is two lines; bring the action fully in view.
    await tester.ensureVisible(_tryAgain);
    await tester.pump();
    await tester.tap(_tryAgain);
    await tester.pump();
    expect(repository.pages, [1, 2, 2]);
    await _answer(tester, repository, 20, hasNext: false);
    await _scrollTo(tester, 1);

    expect(_tryAgain, findsNothing);
    expect(find.text('Fixture article 2.19'), findsOneWidget);
  });

  testWidgets('a failed page that cannot be retried offers "Sign in", never '
      '"Try again" (ADR 0007, D13)', (tester) async {
    final repository = PagedArticleRepository();
    await _pump(tester, repository);
    await _answer(tester, repository, 20, hasNext: true);
    await _scrollTo(tester, 0.7);

    repository.fetches.last.fail(AppErrorCode.notFound);
    await tester.pumpAndSettle();
    await _scrollTo(tester, 1);

    expect(find.widgetWithText(AppButton, 'Sign in'), findsOneWidget);
    expect(_tryAgain, findsNothing);
  });

  testWidgets('appending a page leaves the rows already shown untouched '
      '(section 30.2)', (tester) async {
    final repository = PagedArticleRepository();
    await _pump(tester, repository);
    await _answer(tester, repository, 20, hasNext: true);
    final first = find.byKey(ValueKey<String>(fixtureId(1, 0)));
    final shown = tester.widget(first);

    // Ask for page 2 from the top of the list, so the first row stays built.
    ProviderScope.containerOf(
      tester.element(find.byType(ArticlesScreen)),
    ).read(articlesControllerProvider.notifier).loadNextPage();
    await tester.pump();
    expect(tester.widget(first), same(shown)); // loading: not rebuilt
    await _answer(tester, repository, 20, hasNext: false);

    // The same widget: Flutter skipped the row, so it was not rebuilt.
    expect(tester.widget(first), same(shown));
  });
}
