// The Article detail screen — REQ-FE-003, REQ-FE-004, REQ-UIX-002,
// REQ-UIX-008, REQ-CNT-003, REQ-ERR-003, REQ-A11Y-004, REQ-A11Y-005; ADR 0012
// (mobile contract); ADR 0007 (D13).
//
// Rendered through the app's own router, signed in, over a scripted
// repository, so every state and the "Back to Articles" action are shown as a
// reader meets them. The official text is a committed Part III record.

import 'package:constitutionx/core/errors/app_error.dart';
import 'package:constitutionx/core/routing/app_router.dart';
import 'package:constitutionx/core/theme/app_theme.dart';
import 'package:constitutionx/features/articles/application/articles_controller.dart';
import 'package:constitutionx/features/articles/domain/article_summary.dart';
import 'package:constitutionx/features/articles/presentation/article_detail_screen.dart';
import 'package:constitutionx/features/articles/presentation/articles_screen.dart';
import 'package:constitutionx/features/articles/presentation/official_text_view.dart';
import 'package:constitutionx/features/auth/application/auth_state.dart';
import 'package:constitutionx/shared/components/app_badge.dart';
import 'package:constitutionx/shared/components/app_button.dart';
import 'package:constitutionx/shared/components/app_skeleton.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';

import '../support/progress_fakes.dart';
import '../support/detail_article_repository.dart';
import '../support/part_iii_texts.dart';

const _id = 'fixture-id-1';

/// The app's router at Article [_id], signed in, with animations off.
Future<DetailArticleRepository> _open(
  WidgetTester tester, {
  double textScale = 1.0,
}) async {
  final repository = DetailArticleRepository();
  final router = buildRouter(
    auth: ValueNotifier<AuthState>(const AuthState.signedIn()),
  );
  addTearDown(router.dispose);
  router.go(AppRoutes.article(_id));
  await tester.pumpWidget(
    ProviderScope(
      overrides: [
        articleRepositoryProvider.overrideWithValue(repository),
        ...noProgress,
      ],
      child: MaterialApp.router(
        theme: AppTheme.light(),
        routerConfig: router,
        builder: (context, child) => MediaQuery(
          data: MediaQuery.of(context).copyWith(
            disableAnimations: true,
            textScaler: TextScaler.linear(textScale),
          ),
          child: child!,
        ),
      ),
    ),
  );
  return repository;
}

Finder _inDetail(Finder matching) =>
    find.descendant(of: find.byType(ArticleDetailScreen), matching: matching);

/// Every string the detail screen renders, visible characters only.
String _rendered(WidgetTester tester) => [
  for (final text in tester.widgetList<Text>(_inDetail(find.byType(Text))))
    text.textSpan?.toPlainText(includeSemanticsLabels: false) ?? text.data!,
].join(' | ');

void main() {
  testWidgets('Initial renders nothing; Loading is a skeleton in the final '
      'layout, not a spinner (REQ-UIX-008)', (tester) async {
    final repository = await _open(tester);

    // The first frame drew Initial: nothing. Its post-frame callback has
    // already started the load, which the next frame shows.
    expect(find.byType(ArticleDetailScreen), findsOneWidget);
    expect(_inDetail(find.byType(AppSkeleton)), findsNothing);
    expect(repository.fetches.single.id, _id);

    await tester.pump();
    expect(repository.fetches, hasLength(1));
    expect(_inDetail(find.byType(AppSkeleton)), findsWidgets);
    expect(find.byType(CircularProgressIndicator), findsNothing);
  });

  testWidgets('Success shows the number, title, badge, official text and '
      'provenance — no id, raw value or reviewer detail (REQ-UIX-002)', (
    tester,
  ) async {
    final repository = await _open(tester);
    await tester.pump();
    repository.fetches.single.succeed(
      fixtureDetail(number: '15', officialText: partIIITexts['15']),
    );
    await tester.pumpAndSettle();

    expect(find.widgetWithText(AppBar, 'Article 15'), findsOneWidget);
    expect(_inDetail(find.text('Article 15 · III')), findsOneWidget);
    expect(_inDetail(find.text('Fixture heading')), findsOneWidget);
    expect(_inDetail(find.byType(AppBadge)), findsOneWidget);
    final view = tester.widget<OfficialTextView>(find.byType(OfficialTextView));
    expect(view.text, partIIITexts['15']); // handed over exactly as served

    expect(_inDetail(find.text('Source')), findsOneWidget);
    expect(_inDetail(find.text('Fixture document')), findsOneWidget);
    expect(_inDetail(find.text('Fixture authority')), findsOneWidget);
    expect(_inDetail(find.text('Version: 1 May 2026')), findsOneWidget);
    expect(_inDetail(find.text('In force from: 1 May 2026')), findsOneWidget);

    final rendered = _rendered(tester);
    for (final hidden in [
      _id,
      'fixture-source-id',
      'constitution', // source_type, a raw value
      'verified',
      '2026-05-01',
      '2026-10-04', // reviewed and updated timestamps
      'reviewer',
    ]) {
      expect(rendered, isNot(contains(hidden)), reason: hidden);
    }
  });

  testWidgets('only verified content carries the badge (REQ-CNT-003); an '
      'Article without a Part shows its reference alone', (tester) async {
    final repository = await _open(tester);
    await tester.pump();
    repository.fetches.single.succeed(
      fixtureDetail(status: VerificationStatus.inReview, part: null),
    );
    await tester.pumpAndSettle();

    expect(_inDetail(find.byType(AppBadge)), findsNothing);
    expect(_inDetail(find.text('In review')), findsOneWidget);
    // No Part: the reference line reads as the app bar does.
    expect(_inDetail(find.text('Article 12X')), findsNWidgets(2));
    expect(_inDetail(find.textContaining('·')), findsNothing);
  });

  testWidgets('a version that is not a date is shown as served; no text is '
      'invented when there is none', (tester) async {
    final repository = await _open(tester);
    await tester.pump();
    repository.fetches.single.succeed(
      fixtureDetail(version: 'fixture-v2', officialText: null),
    );
    await tester.pumpAndSettle();

    expect(_inDetail(find.text('Version: fixture-v2')), findsOneWidget);
    expect(find.byType(OfficialTextView), findsNothing);
    expect(
      _inDetail(
        find.text('The official text of this Article is not available yet.'),
      ),
      findsOneWidget,
    );
  });

  testWidgets('a retryable failure offers "Try again", which loads again '
      '(REQ-ERR-003)', (tester) async {
    final repository = await _open(tester);
    await tester.pump();
    repository.fetches.single.fail(AppErrorCode.offline);
    await tester.pumpAndSettle();

    expect(_inDetail(find.text(AppErrorCode.offline.message)), findsOneWidget);
    expect(find.widgetWithText(AppButton, 'Back to Articles'), findsNothing);
    await tester.tap(find.widgetWithText(AppButton, 'Try again'));
    await tester.pump();
    expect(repository.fetches, hasLength(2));
    repository.fetches.last.succeed(fixtureDetail());
    await tester.pumpAndSettle();

    expect(_inDetail(find.text('Fixture heading')), findsOneWidget);
  });

  testWidgets('an Article that is not served offers "Back to Articles", never '
      '"Try again", and goes back to the list (ADR 0007)', (tester) async {
    final repository = await _open(tester);
    await tester.pump();
    repository.fetches.single.fail(AppErrorCode.notFound);
    await tester.pumpAndSettle();

    expect(_inDetail(find.text(AppErrorCode.notFound.message)), findsOneWidget);
    expect(find.widgetWithText(AppButton, 'Try again'), findsNothing);
    await tester.tap(find.widgetWithText(AppButton, 'Back to Articles'));
    await tester.pumpAndSettle();

    expect(find.byType(ArticleDetailScreen), findsNothing);
    expect(find.byType(ArticlesScreen), findsOneWidget);
  });

  testWidgets('the title, reference, badge and source read sensibly to a '
      'screen reader (REQ-A11Y-004)', (tester) async {
    final handle = tester.ensureSemantics();
    final repository = await _open(tester);
    await tester.pump();
    repository.fetches.single.succeed(
      fixtureDetail(number: '15', officialText: partIIITexts['15']),
    );
    await tester.pumpAndSettle();

    final title = tester.getSemantics(_inDetail(find.text('Fixture heading')));
    expect(title.label, 'Fixture heading');
    expect(title.flagsCollection.isHeader, isTrue);
    expect(find.bySemanticsLabel('Article 15 · III'), findsOneWidget);
    expect(find.bySemanticsLabel('Verified source'), findsOneWidget);
    expect(find.bySemanticsLabel('Version: 1 May 2026'), findsOneWidget);
    // The official text keeps its own announcements.
    expect(
      find.bySemanticsLabel(RegExp(r'note 2\[\(5\) Nothing')),
      findsOneWidget,
    );
    handle.dispose();
  });

  testWidgets('the longest Article is usable at 200% text, skeleton and '
      'content alike (REQ-A11Y-005)', (tester) async {
    final longest = partIIITexts.values.reduce(
      (a, b) => a.length >= b.length ? a : b,
    );
    final repository = await _open(tester, textScale: 2.0);
    await tester.pump();
    expect(tester.takeException(), isNull);
    repository.fetches.single.succeed(fixtureDetail(officialText: longest));
    await tester.pumpAndSettle();

    expect(tester.takeException(), isNull);
    expect(find.byType(OfficialTextView), findsOneWidget);
    await tester.drag(
      _inDetail(find.byType(Scrollable)),
      const Offset(0, -20000),
    );
    await tester.pumpAndSettle();
    expect(tester.takeException(), isNull);
    expect(_inDetail(find.text('Fixture document')), findsOneWidget);
  });

  test('dates read as words', () {
    expect(humanDate(DateTime.utc(2026, 5, 1)), '1 May 2026');
    expect(humanDate(DateTime.utc(1979, 12, 31)), '31 December 1979');
  });
}
