// The session around an Article — REQ-FE-006, REQ-CACHE-010; ADR 0011
// (refresh once, D17, no `from`); ADR 0012 (mobile contract).
//
// The whole app over the scripted Part III API. An expired access token on
// the detail is refreshed once and the read retried once; a refused refresh
// signs the reader out, so an expired session cannot leave them on the
// Article (ADR 0012); and a deep link while signed out leads to sign-in, after
// which the reader lands on Articles, never on a location from outside.

import 'package:constitutionx/core/routing/app_router.dart';
import 'package:constitutionx/features/articles/application/articles_controller.dart';
import 'package:constitutionx/features/articles/data/articles_remote_data_source.dart';
import 'package:constitutionx/features/articles/presentation/article_detail_screen.dart';
import 'package:constitutionx/features/articles/presentation/articles_screen.dart';
import 'package:constitutionx/features/articles/presentation/official_text_view.dart';
import 'package:constitutionx/features/auth/presentation/sign_in_screen.dart';
import 'package:constitutionx/main.dart';
import 'package:constitutionx/shared/models/view_state.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';

import '../support/progress_fakes.dart';
import '../support/fake_api_adapter.dart';
import '../support/part_iii_api.dart';
import '../support/part_iii_texts.dart';

void main() {
  testWidgets('an expired access token on the Article is refreshed once, '
      'stored, and the read retried once with the new one (ADR 0011)', (
    tester,
  ) async {
    final log = <String>[];
    final answers = [
      json(401, envelope('AUTH_SESSION_EXPIRED')),
      json(200, partIIIDetail('21A')),
    ];
    final app = await startPartIIIApp(
      tester,
      log: log,
      script: (api) => api
        ..on('GET', partIIIPath('21A'), (_) => answers.removeAt(0))
        ..on(
          'POST',
          '/auth/refresh',
          (_) => json(200, tokenPair('a-2', 'r-2')),
        ),
    );

    appRouter(tester).go(AppRoutes.article(partIIIId('21A')));
    await pumpUntil(
      tester,
      () => find.byType(OfficialTextView).evaluate().isNotEmpty,
    );
    await tester.pumpAndSettle();

    // The Article's own requests; the progress panel's reads are checked apart.
    expect(withoutProgressReads(log), [
      'store.read',
      'GET $articlesPath Bearer access-1',
      'GET ${partIIIPath('21A')} Bearer access-1',
      'POST /auth/refresh no bearer',
      'store.write',
      'GET ${partIIIPath('21A')} Bearer a-2',
    ]);
    expect(readProgress(log), isTrue);
    expect(app.store.stored?.accessToken, 'a-2');
    expect(find.text(partIIITitles['21A']!), findsOneWidget);
  });

  testWidgets('a refused refresh signs the reader out: the guard shows '
      "sign-in, the session and the reader's data are gone, and the read is "
      'never retried (D17; REQ-CACHE-010)', (tester) async {
    final app = await startPartIIIApp(
      tester,
      script: (api) => api
        ..on(
          'GET',
          partIIIPath('21A'),
          (_) => json(401, envelope('AUTH_SESSION_EXPIRED')),
        )
        ..on(
          'POST',
          '/auth/refresh',
          (_) => json(401, envelope('AUTH_SESSION_EXPIRED')),
        ),
    );
    expect(
      ProviderScope.containerOf(
        tester.element(find.byType(ConstitutionXApp)),
      ).read(articlesControllerProvider),
      isA<ViewSuccess<Object?>>(),
    ); // there is user data to purge

    appRouter(tester).go(AppRoutes.article(partIIIId('21A')));
    await pumpUntil(
      tester,
      () => find.byType(SignInScreen).evaluate().isNotEmpty,
    );
    await tester.pumpAndSettle();

    expect(find.byType(ArticleDetailScreen), findsNothing);
    expect(app.store.stored, isNull);
    expect(app.api.count('GET', partIIIPath('21A')), 1); // never retried
    expect(app.api.count('POST', '/auth/refresh'), 1); // never looped
    expect(
      ProviderScope.containerOf(
        tester.element(find.byType(ConstitutionXApp)),
      ).read(articlesControllerProvider),
      isA<ViewInitial<Object?>>(),
    );
  });

  testWidgets('signed out, a deep link leads to sign-in; signing in lands on '
      'Articles, not the Article, which is never fetched (ADR 0011)', (
    tester,
  ) async {
    final log = <String>[];
    final app = await startPartIIIApp(tester, signedIn: false, log: log);

    appRouter(tester).go(AppRoutes.article(partIIIId('21A')));
    await tester.pumpAndSettle();
    expect(find.byType(SignInScreen), findsOneWidget);

    await signInAsA2(tester, app.api);

    expect(find.byType(ArticlesScreen), findsOneWidget);
    expect(find.byType(ArticleDetailScreen), findsNothing);
    expect(app.api.count('GET', partIIIPath('21A')), 0);
    expect(log, [
      'store.read',
      'POST /auth/login no bearer',
      'store.write',
      'GET $articlesPath Bearer a-2',
    ]);
  });
}
