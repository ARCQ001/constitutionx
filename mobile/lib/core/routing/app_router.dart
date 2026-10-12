/// Routing — REQ-FE-009, REQ-UIX-005.
///
/// GoRouter with a single redirect guard. REQ-FE-009 forbids ad-hoc
/// `Navigator.push` for top-level destinations: every such destination is
/// declared here so deep links and the back stack behave predictably
/// (REQ-UIX-005).
///
/// The guard is [authRedirect] (ADR 0011, Mobile). Signed out, every route
/// leads to sign-in except the public ones: sign-in, registration and, in
/// debug builds, the gallery. Signed in, sign-in and registration lead to
/// Articles. There is no `from` parameter, so no redirect ever goes to a
/// location someone else supplied. Auth code never navigates: the guard re-runs
/// whenever the auth state changes.
///
/// Signed in, the app is a shell with one bottom-navigation destination per
/// working module — Home, Articles, Learn, Quizzes and Profile — each keeping
/// its own back stack ([AppShell]). A module joins the navigation only once it
/// works end to end against its real API; nothing is shown as a placeholder.
/// Articles (`/`) stays the landing route, so every existing link and the
/// first screen after sign-in are unchanged; Home is one tap away.
///
/// One Article is `/articles/:id`, a child of Articles, so a deep link opens it
/// over the list, which Back returns to (ADR 0012, mobile contract). It is
/// shown on the root navigator, above the shell, so it can be pushed from any
/// tab: a module's Article row pushes the same `/articles/:id` (ADR 0013, P6),
/// and Back pops it to reveal that module, still in its tab, and then Learn.
/// One Learn module is `/learn/:moduleId`, over Learn. Profile's edit and
/// delete screens are children of Profile. One quiz is `/quizzes/:quizId`,
/// over Quizzes; its result belongs to that screen, not to a route, so a link
/// can never open a result out of context.
library;

import 'package:flutter/foundation.dart';
import 'package:flutter/material.dart';
import 'package:go_router/go_router.dart';

import '../../features/articles/presentation/article_detail_screen.dart';
import '../../features/articles/presentation/articles_screen.dart';
import '../../features/auth/application/auth_state.dart';
import '../../features/auth/presentation/register_screen.dart';
import '../../features/auth/presentation/sign_in_screen.dart';
import '../../features/home/presentation/home_screen.dart';
import '../../features/learn/presentation/learn_module_screen.dart';
import '../../features/learn/presentation/learn_screen.dart';
import '../../features/profile/presentation/delete_account_screen.dart';
import '../../features/profile/presentation/edit_profile_screen.dart';
import '../../features/profile/presentation/profile_screen.dart';
import '../../features/progress/presentation/progress_sync_host.dart';
import '../../features/quiz/presentation/quiz_list_screen.dart';
import '../../features/quiz/presentation/quiz_screen.dart';
import '../../shared/components/app_navigation.dart';
import '../../shared/gallery/component_gallery_screen.dart';

/// Where an Article was opened from, carried as the route's `extra` when it is
/// pushed. It only names the way back; a deep link has none, and Back then
/// leads to Articles.
enum ArticleOrigin { articles, learnModule }

abstract final class AppRoutes {
  static const String articles = '/';
  static const String home = '/home';
  static const String learn = '/learn';
  static const String quizzes = '/quizzes';
  static const String profile = '/profile';
  static const String editProfile = '/profile/edit';
  static const String deleteAccount = '/profile/delete';
  static const String signIn = '/sign-in';
  static const String register = '/register';
  static const String gallery = '/_gallery';

  /// Article [id]'s detail, under Articles.
  static String article(String id) => '/articles/${Uri.encodeComponent(id)}';

  /// Learn module [id], under Learn.
  static String learnModule(String id) => '/learn/${Uri.encodeComponent(id)}';

  /// Quiz [id], under Quizzes.
  static String quiz(String id) => '/quizzes/${Uri.encodeComponent(id)}';
}

/// Where [location] leads for [auth], or null to stay there. [debug] is
/// whether this build has the gallery, which is public where it exists.
String? authRedirect(
  AuthState auth,
  String location, {
  bool debug = kDebugMode,
}) {
  final entry = location == AppRoutes.signIn || location == AppRoutes.register;
  final public = entry || (debug && location == AppRoutes.gallery);
  return switch (auth) {
    SignedOut() => public ? null : AppRoutes.signIn,
    SignedIn() => entry ? AppRoutes.articles : null,
  };
}

/// The bottom-navigation destinations, in [AppShell] branch order.
const shellDestinations = <AppNavDestination>[
  AppNavDestination(
    label: 'Home',
    icon: Icons.home_outlined,
    selectedIcon: Icons.home,
  ),
  AppNavDestination(
    label: 'Articles',
    icon: Icons.menu_book_outlined,
    selectedIcon: Icons.menu_book,
  ),
  AppNavDestination(
    label: 'Learn',
    icon: Icons.school_outlined,
    selectedIcon: Icons.school,
  ),
  AppNavDestination(
    label: 'Quizzes',
    icon: Icons.quiz_outlined,
    selectedIcon: Icons.quiz,
  ),
  AppNavDestination(
    label: 'Profile',
    icon: Icons.person_outline,
    selectedIcon: Icons.person,
  ),
];

/// The signed-in frame: the current branch above the bottom navigation.
class AppShell extends StatelessWidget {
  const AppShell({required this.shell, super.key});

  final StatefulNavigationShell shell;

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      // Drains queued progress on resume and after sign-in (section 31).
      body: ProgressSyncHost(child: shell),
      bottomNavigationBar: AppNavBar(
        destinations: shellDestinations,
        selectedIndex: shell.currentIndex,
        // Tapping the current destination again returns to its first screen.
        onDestinationSelected: (index) =>
            shell.goBranch(index, initialLocation: index == shell.currentIndex),
      ),
    );
  }
}

/// Builds the application router. [auth] is kept current by the app, and the
/// guard re-runs on every change to it. Without it every visitor counts as
/// signed out, so only the public routes can be reached.
GoRouter buildRouter({ValueListenable<AuthState>? auth}) {
  // The navigator above the shell, where an Article is shown whichever tab
  // opened it. One per router, so each app owns its own.
  final rootNavigatorKey = GlobalKey<NavigatorState>(debugLabel: 'root');
  return GoRouter(
    navigatorKey: rootNavigatorKey,
    initialLocation: AppRoutes.articles,
    refreshListenable: auth,
    routes: <RouteBase>[
      StatefulShellRoute.indexedStack(
        builder: (context, state, shell) => AppShell(shell: shell),
        branches: [
          StatefulShellBranch(
            routes: [
              GoRoute(
                path: AppRoutes.home,
                name: 'home',
                builder: (context, state) => const HomeScreen(),
              ),
            ],
          ),
          StatefulShellBranch(
            routes: [
              GoRoute(
                path: AppRoutes.articles,
                name: 'articles',
                builder: (context, state) => const ArticlesScreen(),
                routes: <RouteBase>[
                  GoRoute(
                    path: 'articles/:id',
                    name: 'article',
                    // Above the shell, so any tab can push it and Back
                    // returns to that tab as it was left.
                    parentNavigatorKey: rootNavigatorKey,
                    builder: (context, state) => ArticleDetailScreen(
                      articleId: state.pathParameters['id']!,
                      backLabel: state.extra == ArticleOrigin.learnModule
                          ? 'Back to module'
                          : 'Back to Articles',
                    ),
                  ),
                ],
              ),
            ],
          ),
          StatefulShellBranch(
            routes: [
              GoRoute(
                path: AppRoutes.learn,
                name: 'learn',
                builder: (context, state) => const LearnScreen(),
                routes: <RouteBase>[
                  GoRoute(
                    path: ':moduleId',
                    name: 'learn-module',
                    builder: (context, state) => LearnModuleScreen(
                      moduleId: state.pathParameters['moduleId']!,
                    ),
                  ),
                ],
              ),
            ],
          ),
          StatefulShellBranch(
            routes: [
              GoRoute(
                path: AppRoutes.quizzes,
                name: 'quizzes',
                builder: (context, state) => const QuizListScreen(),
                routes: <RouteBase>[
                  GoRoute(
                    path: ':quizId',
                    name: 'quiz',
                    builder: (context, state) =>
                        QuizScreen(quizId: state.pathParameters['quizId']!),
                  ),
                ],
              ),
            ],
          ),
          StatefulShellBranch(
            routes: [
              GoRoute(
                path: AppRoutes.profile,
                name: 'profile',
                builder: (context, state) => const ProfileScreen(),
                routes: <RouteBase>[
                  GoRoute(
                    path: 'edit',
                    name: 'edit-profile',
                    builder: (context, state) => const EditProfileScreen(),
                  ),
                  GoRoute(
                    path: 'delete',
                    name: 'delete-account',
                    builder: (context, state) => const DeleteAccountScreen(),
                  ),
                ],
              ),
            ],
          ),
        ],
      ),
      GoRoute(
        path: AppRoutes.signIn,
        name: 'sign-in',
        builder: (context, state) => const SignInScreen(),
      ),
      GoRoute(
        path: AppRoutes.register,
        name: 'register',
        builder: (context, state) => const RegisterScreen(),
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
