/// Routing — REQ-FE-009, REQ-UIX-005.
///
/// GoRouter with a single redirect guard. REQ-FE-009 forbids ad-hoc
/// `Navigator.push` for top-level destinations: every such destination is
/// declared here so deep links and the back stack behave predictably
/// (REQ-UIX-005).
///
/// The guard is [authRedirect] (ADR 0011, Mobile). Signed out, every route
/// leads to sign-in except sign-in itself and, in debug builds, the gallery;
/// signed in, sign-in leads to Articles. There is no `from` parameter, so no
/// redirect ever goes to a location someone else supplied. Auth code never
/// navigates: the guard re-runs whenever the auth state changes.
///
/// One Article is `/articles/:id`, a child of Articles, so the guard covers it
/// like every other private route, and a deep link opens it over the list,
/// which Back returns to (ADR 0012, mobile contract).
library;

import 'package:flutter/foundation.dart';
import 'package:go_router/go_router.dart';

import '../../features/articles/presentation/article_detail_screen.dart';
import '../../features/articles/presentation/articles_screen.dart';
import '../../features/auth/application/auth_state.dart';
import '../../features/auth/presentation/sign_in_screen.dart';
import '../../shared/gallery/component_gallery_screen.dart';

abstract final class AppRoutes {
  static const String articles = '/';
  static const String signIn = '/sign-in';
  static const String gallery = '/_gallery';

  /// Article [id]'s detail, under Articles.
  static String article(String id) => '/articles/${Uri.encodeComponent(id)}';
}

/// Where [location] leads for [auth], or null to stay there. [debug] is
/// whether this build has the gallery, which is public where it exists.
String? authRedirect(
  AuthState auth,
  String location, {
  bool debug = kDebugMode,
}) {
  final public =
      location == AppRoutes.signIn || (debug && location == AppRoutes.gallery);
  return switch (auth) {
    SignedOut() => public ? null : AppRoutes.signIn,
    SignedIn() => location == AppRoutes.signIn ? AppRoutes.articles : null,
  };
}

/// Builds the application router. [auth] is kept current by the app, and the
/// guard re-runs on every change to it. Without it every visitor counts as
/// signed out, so only the public routes can be reached.
GoRouter buildRouter({ValueListenable<AuthState>? auth}) {
  return GoRouter(
    initialLocation: AppRoutes.articles,
    refreshListenable: auth,
    routes: <RouteBase>[
      GoRoute(
        path: AppRoutes.articles,
        name: 'articles',
        builder: (context, state) => const ArticlesScreen(),
        routes: <RouteBase>[
          GoRoute(
            path: 'articles/:id',
            name: 'article',
            builder: (context, state) =>
                ArticleDetailScreen(articleId: state.pathParameters['id']!),
          ),
        ],
      ),
      GoRoute(
        path: AppRoutes.signIn,
        name: 'sign-in',
        builder: (context, state) => const SignInScreen(),
      ),
      // Debug-only (REQ-DS-006). Excluded from release builds so the gallery
      // can never be reached in a shipped app (REQ-ENV-003).
      if (kDebugMode)
        GoRoute(
          path: AppRoutes.gallery,
          name: 'gallery',
          builder: (context, state) => const ComponentGalleryScreen(),
        ),
    ],
    redirect: (context, state) => authRedirect(
      auth?.value ?? const AuthState.signedOut(),
      state.uri.path,
    ),
  );
}
