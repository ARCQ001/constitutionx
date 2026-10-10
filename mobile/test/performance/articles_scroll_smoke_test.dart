// Performance smoke — REQ-PERF-002, REQ-PERF-005, section 36.3.
//
// Section 36.3 asks for a smoke test that scrolls a long list without a
// dropped-frame regression. These run on the test binding, not a device, so
// the absolute milliseconds are not a device measurement and must not be
// reported as one. What they do catch, cheaply and every run, is the class of
// regression that matters here: building the whole dataset instead of the
// visible window, or doing work per frame that should not be there.
//
// The real 60 FPS / janky-frame numbers in section 30.1 need a physical
// mid-range device and are verified at the phase gate.

import 'package:constitutionx/features/articles/application/articles_controller.dart';
import 'package:constitutionx/features/articles/domain/article_repository.dart';
import 'package:constitutionx/features/articles/domain/article_detail.dart';
import 'package:constitutionx/features/articles/domain/article_page.dart';
import 'package:constitutionx/core/errors/app_error.dart';
import 'package:dio/dio.dart';
import 'package:constitutionx/features/articles/domain/article_summary.dart';
import 'package:constitutionx/features/articles/presentation/articles_screen.dart';
import 'package:constitutionx/core/theme/app_theme.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';

/// A page far larger than the 20 fixed by section 30.1, to make a full
/// materialisation obvious if one ever creeps in.
const _itemCount = 1000;

List<ArticleSummary> _fixtures(int count) => List.generate(
  count,
  (i) => ArticleSummary(
    id: 'fixture-$i',
    number: '$i',
    title: 'Fixture article $i',
    verificationStatus: i.isEven
        ? VerificationStatus.verified
        : VerificationStatus.inReview,
    part: 'Part 0',
  ),
);

class _BulkRepository implements ArticleRepository {
  @override
  Future<ArticlePage> fetchArticles({
    int page = 1,
    int pageSize = 20,
    CancelToken? cancelToken,
  }) async {
    final items = _fixtures(_itemCount);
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

void main() {
  testWidgets('a $_itemCount-row list builds only its visible window', (
    tester,
  ) async {
    await tester.pumpWidget(
      ProviderScope(
        overrides: [
          articleRepositoryProvider.overrideWithValue(_BulkRepository()),
        ],
        child: MaterialApp(
          theme: AppTheme.light(),
          home: const ArticlesScreen(),
        ),
      ),
    );
    await tester.pumpAndSettle();

    final built = find.byType(ArticleListItem).evaluate().length;

    // REQ-PERF-002: the complete dataset MUST NOT be held in memory as
    // widgets. On an 800x600 test surface only a couple of dozen rows fit.
    expect(built, lessThan(60), reason: 'built $built of $_itemCount rows');
    expect(built, greaterThan(0));
  });

  testWidgets('scrolling a long list stays responsive', (tester) async {
    await tester.pumpWidget(
      ProviderScope(
        overrides: [
          articleRepositoryProvider.overrideWithValue(_BulkRepository()),
        ],
        child: MaterialApp(
          theme: AppTheme.light(),
          home: const ArticlesScreen(),
        ),
      ),
    );
    await tester.pumpAndSettle();

    final stopwatch = Stopwatch()..start();
    for (var i = 0; i < 10; i++) {
      await tester.drag(find.byType(ListView), const Offset(0, -600));
      await tester.pump();
    }
    stopwatch.stop();

    // Not a device frame time. A generous ceiling that stays quiet on normal
    // runs and fails loudly if scrolling starts doing real work per frame.
    expect(
      stopwatch.elapsedMilliseconds,
      lessThan(4000),
      reason:
          '10 drag-and-pump cycles took ${stopwatch.elapsedMilliseconds} ms',
    );
    expect(tester.takeException(), isNull);
  });

  testWidgets('the visible window stays bounded after scrolling', (
    tester,
  ) async {
    await tester.pumpWidget(
      ProviderScope(
        overrides: [
          articleRepositoryProvider.overrideWithValue(_BulkRepository()),
        ],
        child: MaterialApp(
          theme: AppTheme.light(),
          home: const ArticlesScreen(),
        ),
      ),
    );
    await tester.pumpAndSettle();

    await tester.drag(find.byType(ListView), const Offset(0, -20000));
    await tester.pumpAndSettle();

    // Off-screen rows are disposed rather than accumulated.
    expect(find.byType(ArticleListItem).evaluate().length, lessThan(60));
  });

  testWidgets(
    'every list row is isolated by a RepaintBoundary (REQ-PERF-002)',
    (tester) async {
      await tester.pumpWidget(
        ProviderScope(
          overrides: [
            articleRepositoryProvider.overrideWithValue(_BulkRepository()),
          ],
          child: MaterialApp(
            theme: AppTheme.light(),
            home: const ArticlesScreen(),
          ),
        ),
      );
      await tester.pumpAndSettle();

      final rows = find.byType(ArticleListItem).evaluate().length;
      final boundaries = find
          .ancestor(
            of: find.byType(ArticleListItem),
            matching: find.byType(RepaintBoundary),
          )
          .evaluate()
          .length;

      expect(boundaries, greaterThanOrEqualTo(rows));
    },
  );
}
