/// Routing — REQ-FE-009, REQ-UIX-005.
///
/// GoRouter with a single redirect guard. REQ-FE-009 forbids ad-hoc
/// `Navigator.push` for top-level destinations: every such destination is
/// declared here so deep links and the back stack behave predictably
/// (REQ-UIX-005).
library;

import 'package:flutter/foundation.dart';
import 'package:go_router/go_router.dart';

import '../../features/articles/presentation/articles_screen.dart';
import '../../shared/gallery/component_gallery_screen.dart';

abstract final class AppRoutes {
  static const String articles = '/';
  static const String gallery = '/_gallery';
}

/// Builds the application router.
///
/// [redirect] is the **single** auth guard REQ-FE-009 asks for. Phase 1 has no
/// authentication — that is Phase 4 — so it currently permits every route. It
/// exists as one function, rather than scattered checks, so Phase 4 changes
/// exactly one place.
GoRouter buildRouter() {
  return GoRouter(
    initialLocation: AppRoutes.articles,
    routes: <RouteBase>[
      GoRoute(
        path: AppRoutes.articles,
        name: 'articles',
        builder: (context, state) => const ArticlesScreen(),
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
    redirect: (context, state) => null,
  );
}
