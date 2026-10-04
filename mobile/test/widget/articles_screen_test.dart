// Articles screen widget tests — REQ-FE-004, REQ-UIX-008, REQ-UIX-009,
// REQ-UIX-010, REQ-A11Y-003, REQ-A11Y-005, REQ-UIX-002.
//
// REQ-FE-004 requires all four states to be visually implemented and covered
// by widget tests. This file renders each one and asserts what the user
// actually sees, not merely that the widget built.

import 'dart:async';

import 'package:constitutionx/core/config/app_config.dart';
import 'package:constitutionx/core/errors/app_error.dart';
import 'package:constitutionx/core/theme/app_spacing.dart';
import 'package:constitutionx/core/theme/app_theme.dart';
import 'package:constitutionx/features/articles/application/articles_controller.dart';
import 'package:constitutionx/features/articles/domain/article_repository.dart';
import 'package:constitutionx/features/articles/domain/article_detail.dart';
import 'package:constitutionx/features/articles/domain/article_page.dart';
import 'package:dio/dio.dart';
import 'package:constitutionx/features/articles/domain/article_summary.dart';
import 'package:constitutionx/features/articles/presentation/articles_screen.dart';
import 'package:constitutionx/features/auth/presentation/sign_in_screen.dart';
import 'package:constitutionx/main.dart';
import 'package:constitutionx/shared/components/app_badge.dart';
import 'package:constitutionx/shared/components/app_button.dart';
import 'package:constitutionx/shared/components/app_error_state.dart';
import 'package:constitutionx/shared/components/app_skeleton.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';

import '../support/fake_token_store.dart';

const _config = AppConfig(
  apiBaseUrl: 'https://api.example.test',
  environment: AppEnvironment.development,
);

const _articles = [
  ArticleSummary(
    id: 'fixture-1',
    number: '00',
    title: 'Fixture article one',
    verificationStatus: VerificationStatus.verified,
    part: 'Part 0',
  ),
  ArticleSummary(
    id: 'fixture-2',
    number: '01',
    title: 'Fixture article two',
    verificationStatus: VerificationStatus.inReview,
  ),
];

class _StubRepository implements ArticleRepository {
  _StubRepository({this.result = const [], this.error, this.completer});

  final List<ArticleSummary> result;
  final AppError? error;

  /// When supplied, the fetch waits on this, so the Loading state can be
  /// observed rather than raced past.
  final Completer<void>? completer;
  int fetches = 0;

  @override
  Future<ArticlePage> fetchArticles({
    int page = 1,
    int pageSize = 20,
    CancelToken? cancelToken,
  }) async {
    fetches++;
    if (completer != null) await completer!.future;
    if (error != null) throw error!;
    return ArticlePage(
      items: result,
      page: page,
      pageSize: pageSize,
      total: result.length,
      hasNext: false,
    );
  }

  @override
  Future<ArticleDetail> fetchArticle(String id, {CancelToken? cancelToken}) =>
      throw const AppError(AppErrorCode.notFound);
}

Widget _harness(ArticleRepository repository, {double textScale = 1.0}) {
  return ProviderScope(
    overrides: [articleRepositoryProvider.overrideWithValue(repository)],
    child: MaterialApp(
      theme: AppTheme.light(),
      home: MediaQuery(
        data: MediaQueryData(textScaler: TextScaler.linear(textScale)),
        child: const ArticlesScreen(),
      ),
    ),
  );
}

void main() {
  testWidgets('Loading shows a skeleton, not a spinner (REQ-UIX-008)', (
    tester,
  ) async {
    final gate = Completer<void>();
    await tester.pumpWidget(_harness(_StubRepository(completer: gate)));
    await tester.pump(); // run the post-frame callback that starts the load

    expect(find.byType(AppListItemSkeleton), findsWidgets);
    expect(find.byType(CircularProgressIndicator), findsNothing);

    gate.complete();
    await tester.pumpAndSettle();
  });

  testWidgets('Success renders one row per Article', (tester) async {
    await tester.pumpWidget(_harness(_StubRepository(result: _articles)));
    await tester.pumpAndSettle();

    expect(find.byType(ArticleListItem), findsNWidgets(2));
    expect(find.text('Fixture article one'), findsOneWidget);
    expect(find.text('Article 00 · Part 0'), findsOneWidget);
    expect(find.byType(AppListItemSkeleton), findsNothing);
  });

  testWidgets('Success never shows a UUID or a raw enum (REQ-UIX-002)', (
    tester,
  ) async {
    await tester.pumpWidget(_harness(_StubRepository(result: _articles)));
    await tester.pumpAndSettle();

    final rendered = tester
        .widgetList<Text>(find.byType(Text))
        .map((t) => t.data ?? '')
        .join(' | ');

    expect(rendered, isNot(contains('fixture-1')));
    expect(rendered, isNot(contains('inReview')));
    expect(rendered, isNot(contains('in_review')));
    // The human label is shown instead.
    expect(rendered, contains('In review'));
  });

  testWidgets('a verified Article carries the verified-source badge', (
    tester,
  ) async {
    await tester.pumpWidget(_harness(_StubRepository(result: _articles)));
    await tester.pumpAndSettle();

    expect(find.byType(AppBadge), findsOneWidget);
    expect(find.text('Verified source'), findsOneWidget);
  });

  testWidgets('Empty explains itself and offers an action (REQ-UIX-009)', (
    tester,
  ) async {
    await tester.pumpWidget(_harness(_StubRepository()));
    await tester.pumpAndSettle();

    expect(find.text('No Articles yet'), findsOneWidget);
    expect(find.byIcon(Icons.menu_book_outlined), findsOneWidget);
    expect(find.text('Check again'), findsOneWidget);
    expect(find.byType(ArticleListItem), findsNothing);
  });

  testWidgets('the empty action retries the load', (tester) async {
    await tester.pumpWidget(_harness(_StubRepository()));
    await tester.pumpAndSettle();

    await tester.tap(find.text('Check again'));
    await tester.pumpAndSettle();

    // Still empty, and still an honest empty state rather than an error.
    expect(find.text('No Articles yet'), findsOneWidget);
  });

  testWidgets('Error shows a human message and a retry (REQ-UIX-010)', (
    tester,
  ) async {
    final repository = _StubRepository(
      error: const AppError(AppErrorCode.upstreamUnavailable),
    );
    await tester.pumpWidget(_harness(repository));
    await tester.pumpAndSettle();

    expect(find.text(AppErrorCode.upstreamUnavailable.message), findsOneWidget);
    expect(find.text('Try again'), findsOneWidget);
    expect(find.byIcon(Icons.error_outline), findsOneWidget);

    await tester.tap(find.text('Try again'));
    await tester.pumpAndSettle();
    expect(repository.fetches, 2);
  });

  // REQ-UIX-010 and REQ-ERR-003: this state's next action is "Sign in" (ADR
  // 0007, D13). This replaces the Phase 1 tripwire, which asserted that there
  // was no action at all; ADR 0007's exit condition is a test that REQUIRES
  // one, and checks that it leads to sign-in.
  testWidgets('a non-retryable error REQUIRES a next action: "Sign in", which '
      'ends the session and leads to sign-in (ADR 0007)', (tester) async {
    final store = FakeTokenStore(stored: sessionOf('access-1', 'refresh-1'));
    final overrides = await bootstrap(
      config: _config,
      store: store,
      clock: () => fixtureTime,
    );
    await tester.pumpWidget(
      ProviderScope(
        overrides: [
          ...overrides,
          articleRepositoryProvider.overrideWithValue(
            _StubRepository(
              error: const AppError(AppErrorCode.authSessionExpired),
            ),
          ),
        ],
        child: const ConstitutionXApp(),
      ),
    );
    await tester.pumpAndSettle();

    final errorState = find.byType(AppErrorState);
    expect(find.text(AppErrorCode.authSessionExpired.message), findsOneWidget);
    final action = find.descendant(
      of: errorState,
      matching: find.widgetWithText(AppButton, 'Sign in'),
    );
    expect(action, findsOneWidget);
    expect(find.text('Try again'), findsNothing); // retrying cannot help
    expect(
      find.descendant(of: action, matching: find.byIcon(Icons.login)),
      findsOneWidget,
    );
    expect(
      tester.getSize(action).height,
      greaterThanOrEqualTo(AppTouchTarget.minimum),
    );

    await tester.tap(action);
    await tester.pumpAndSettle();

    expect(find.byType(SignInScreen), findsOneWidget);
    expect(find.byType(ArticlesScreen), findsNothing);
    expect(store.stored, isNull); // ended here, with no server call
  });

  testWidgets('no error code appears as the headline (REQ-UIX-010)', (
    tester,
  ) async {
    await tester.pumpWidget(
      _harness(_StubRepository(error: const AppError(AppErrorCode.internal))),
    );
    await tester.pumpAndSettle();

    final rendered = tester
        .widgetList<Text>(find.byType(Text))
        .map((t) => t.data ?? '')
        .join(' | ');
    expect(rendered, isNot(contains('INTERNAL_ERROR')));
    expect(rendered, isNot(contains('AppError')));
  });

  testWidgets('Initial renders nothing before the load starts (REQ-FE-003)', (
    tester,
  ) async {
    final gate = Completer<void>();
    await tester.pumpWidget(_harness(_StubRepository(completer: gate)));
    // No pump() yet: the post-frame callback has not run, so the state is
    // still Initial rather than Loading.

    expect(find.byType(AppListItemSkeleton), findsNothing);
    expect(find.byType(ArticleListItem), findsNothing);
    expect(find.text('No Articles yet'), findsNothing);

    gate.complete();
    await tester.pumpAndSettle();
  });

  testWidgets('list rows meet the 48 dp touch target (REQ-A11Y-003)', (
    tester,
  ) async {
    await tester.pumpWidget(_harness(_StubRepository(result: _articles)));
    await tester.pumpAndSettle();

    for (final element in find.byType(ArticleListItem).evaluate()) {
      expect(
        tester.getSize(find.byWidget(element.widget)).height,
        greaterThanOrEqualTo(AppTouchTarget.minimum),
      );
    }
  });

  testWidgets('the empty state survives 200% text scale (REQ-A11Y-005)', (
    tester,
  ) async {
    await tester.pumpWidget(_harness(_StubRepository(), textScale: 2.0));
    await tester.pumpAndSettle();

    expect(tester.takeException(), isNull);
    expect(find.text('No Articles yet'), findsOneWidget);
  });

  testWidgets('the "Sign in" error state survives 200% text scale '
      '(REQ-A11Y-005)', (tester) async {
    await tester.pumpWidget(
      _harness(
        _StubRepository(error: const AppError(AppErrorCode.authSessionExpired)),
        textScale: 2.0,
      ),
    );
    await tester.pumpAndSettle();

    expect(tester.takeException(), isNull);
    expect(find.widgetWithText(AppButton, 'Sign in'), findsOneWidget);
  });

  testWidgets('the list survives 200% text scale (REQ-A11Y-005)', (
    tester,
  ) async {
    await tester.pumpWidget(
      _harness(_StubRepository(result: _articles), textScale: 2.0),
    );
    await tester.pumpAndSettle();

    expect(tester.takeException(), isNull);
    expect(find.byType(ArticleListItem), findsNWidgets(2));
  });

  testWidgets('a row reads as one sentence to a screen reader (REQ-A11Y-008)', (
    tester,
  ) async {
    final handle = tester.ensureSemantics();
    await tester.pumpWidget(_harness(_StubRepository(result: _articles)));
    await tester.pumpAndSettle();

    expect(
      find.bySemanticsLabel(
        'Article 00, Fixture article one, Part 0, Verified source',
      ),
      findsOneWidget,
    );
    handle.dispose();
  });

  testWidgets(
    'the list is builder-based, not a full materialisation (REQ-PERF-002)',
    (tester) async {
      await tester.pumpWidget(_harness(_StubRepository(result: _articles)));
      await tester.pumpAndSettle();

      final listView = tester.widget<ListView>(find.byType(ListView));
      // A builder-backed ListView reports a childrenDelegate that builds lazily;
      // ListView(children: [...]) would use a list delegate instead.
      expect(listView.childrenDelegate, isA<SliverChildBuilderDelegate>());
    },
  );
}
