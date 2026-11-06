/// The session's state and every way it changes — REQ-FE-001, REQ-FE-006,
/// REQ-CACHE-010; ADR 0011 (Mobile, D13, D14, D17); Stage 10 decisions
/// S10-D2, S10-D4 and S10-D5.
///
/// The `Notifier` layer. The state starts from the session `main` restored.
/// It becomes signed in when a sign-in is held, and signed out on each of the
/// three ways a session ends: "Sign out" (logout first), Articles' "Sign in"
/// (local only), and the network layer's forced sign-out after a refused
/// refresh. Each of those also resets every user-scoped provider.
library;

import 'package:dio/dio.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_riverpod/misc.dart';

import '../../../core/cache/local_user_data.dart';
import '../../../core/network/api_client.dart';
import '../../../core/security/session_owner.dart';
import '../../../core/security/session_signal.dart';
import '../../../core/security/token_store.dart';
import '../data/auth_remote_data_source.dart';
import '../data/auth_repository_impl.dart';
import '../domain/auth_repository.dart';
import '../domain/credentials.dart';
import 'account_switch.dart';
import 'auth_state.dart';
import 'auth_use_cases.dart';

final authRepositoryProvider = Provider<AuthRepository>(
  (ref) =>
      AuthRepositoryImpl(AuthRemoteDataSource(ref.watch(apiClientProvider))),
);

/// Holds new sessions, asking first when another account's work would go.
final admitSessionProvider = Provider<AdmitSession>(
  (ref) => AdmitSession(
    repository: ref.watch(authRepositoryProvider),
    session: ref.watch(activeSessionProvider),
    localData: ref.watch(localUserDataProvider),
    confirm: ref.read(accountSwitchPromptProvider.notifier).ask,
  ),
);

final signInProvider = Provider<SignIn>(
  (ref) => SignIn(
    ref.watch(authRepositoryProvider),
    ref.watch(admitSessionProvider),
  ),
);

final restoreAccountProvider = Provider<RestoreAccount>(
  (ref) => RestoreAccount(
    ref.watch(authRepositoryProvider),
    ref.watch(admitSessionProvider),
  ),
);

final signOutProvider = Provider<SignOut>(
  (ref) => SignOut(
    ref.watch(authRepositoryProvider),
    ref.watch(activeSessionProvider),
  ),
);

final endSessionProvider = Provider<EndSession>(
  (ref) => EndSession(ref.watch(activeSessionProvider)),
);

/// The providers holding one user's data, reset whenever a session ends
/// (REQ-CACHE-010). Empty here: the composition root lists them, so this
/// feature never imports the features it resets (S10-D5).
final userScopedProvidersProvider = Provider<List<ProviderOrFamily>>(
  (ref) => const [],
);

final authControllerProvider = NotifierProvider<AuthController, AuthState>(
  AuthController.new,
);

class AuthController extends Notifier<AuthState> {
  @override
  AuthState build() {
    final forced = ref.watch(sessionSignalProvider).signOuts.listen((_) {
      _ended();
    });
    ref.onDispose(forced.cancel);
    return ref.watch(activeSessionProvider).tokens == null
        ? const AuthState.signedOut()
        : const AuthState.signedIn();
  }

  /// Signs in with [credentials]. Signed in once the session is held, unless
  /// it was replaced or ended meanwhile (S10-D10). Throws as
  /// [AuthRepository.signIn] does.
  Future<TokenUpdate> signIn(
    Credentials credentials, {
    CancelToken? cancelToken,
  }) async {
    final update = await ref.read(signInProvider)(
      credentials,
      cancelToken: cancelToken,
    );
    if (update != TokenUpdate.discarded) state = const AuthState.signedIn();
    return update;
  }

  /// Restores an account whose deletion is pending and signs in to it
  /// (§47.1). Every user-scoped provider is reset first, so nothing held from
  /// before can show. Throws as [RestoreAccount] does.
  Future<TokenUpdate> restoreAccount(
    Credentials credentials, {
    CancelToken? cancelToken,
  }) async {
    _resetUserScoped();
    final update = await ref.read(restoreAccountProvider)(
      credentials,
      cancelToken: cancelToken,
    );
    if (update != TokenUpdate.discarded) state = const AuthState.signedIn();
    return update;
  }

  /// "Sign out" (D14): logout, then signed out whatever the server answered.
  /// An explicit sign-out also purges everything this user has queued on the
  /// device (REQ-CACHE-010); the screen warns first when anything is unsynced.
  Future<void> signOut() async {
    final owner = sessionOwnerOf(ref.read(activeSessionProvider).tokens);
    try {
      await ref.read(signOutProvider)();
    } finally {
      if (owner != null) await _purge(owner);
      _ended();
    }
  }

  Future<void> _purge(String owner) async {
    try {
      await ref.read(localUserDataProvider).purge(owner);
    } on Exception {
      // The local database could not be written: the rows stay owned by this
      // user and are never sent under another session.
    }
  }

  /// Articles' "Sign in" (ADR 0007, D13): the session ends here, with no
  /// server call, and the guard then shows sign-in.
  Future<void> endSession() async {
    await ref.read(endSessionProvider)();
    _ended();
  }

  void _ended() {
    _resetUserScoped();
    state = const AuthState.signedOut();
  }

  void _resetUserScoped() {
    for (final provider in ref.read(userScopedProvidersProvider)) {
      ref.invalidate(provider);
    }
  }
}
