/// Role Play state — REQ-FE-001, REQ-FE-003, REQ-FE-010; section 19.
///
/// Two `Notifier`s. The scenario list is a plain [ViewState]. A session is
/// keyed by its scenario and auto-disposed: it starts (or resumes) the
/// server's session, then takes one decision at a time.
///
/// A decision's `Idempotency-Key` is made once per choice and kept while that
/// choice is pending: if the answer is lost, "Try again" sends the same key,
/// so the server returns the original step rather than recording a second one.
/// A different choice gets a new key. Nothing here computes a score, status or
/// XP: every number shown is the server's (section 6).
library;

import 'package:dio/dio.dart';
import 'package:flutter/foundation.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../../core/errors/app_error.dart';
import '../../../core/network/api_client.dart';
import '../../../core/network/idempotency.dart';
import '../../../shared/models/view_state.dart';
import '../data/remote_role_play_repository.dart';
import '../domain/role_play.dart';
import '../domain/role_play_repository.dart';

final rolePlayRepositoryProvider = Provider<RolePlayRepository>(
  (ref) => RemoteRolePlayRepository(ref.watch(apiClientProvider)),
);

/// Makes decision keys; replaced in tests.
final rolePlayKeyProvider = Provider<String Function()>(
  (ref) => newIdempotencyKey,
);

// ------------------------------------------------------------------ list

final rolePlayScenariosProvider =
    NotifierProvider.autoDispose<
      RolePlayScenariosController,
      ViewState<List<RolePlayScenario>>
    >(RolePlayScenariosController.new);

class RolePlayScenariosController
    extends Notifier<ViewState<List<RolePlayScenario>>> {
  CancelToken? _inFlight;

  @override
  ViewState<List<RolePlayScenario>> build() {
    ref.onDispose(() => _inFlight?.cancel());
    return const ViewState.initial();
  }

  Future<void> load() async {
    _inFlight?.cancel();
    final token = _inFlight = CancelToken();
    state = const ViewState.loading();
    try {
      final items = await ref
          .read(rolePlayRepositoryProvider)
          .fetchScenarios(cancelToken: token);
      if (!ref.mounted || token.isCancelled) return;
      state = items.isEmpty
          ? const ViewState.empty()
          : ViewState.success(items);
    } on RolePlayRequestCancelled {
      // Disposed or superseded.
    } on AppError catch (error) {
      if (!ref.mounted || token.isCancelled) return;
      state = ViewState.error(
        message: error.message,
        retryable: error.isRetryable,
      );
    }
  }
}

// ------------------------------------------------------------------ roles

final rolePlayRolesProvider =
    NotifierProvider.autoDispose<
      RolePlayRolesController,
      ViewState<List<RolePlayRole>>
    >(RolePlayRolesController.new);

/// The verified roles to learn (powers and limits). Same shape as the list.
class RolePlayRolesController extends Notifier<ViewState<List<RolePlayRole>>> {
  CancelToken? _inFlight;

  @override
  ViewState<List<RolePlayRole>> build() {
    ref.onDispose(() => _inFlight?.cancel());
    return const ViewState.initial();
  }

  Future<void> load() async {
    _inFlight?.cancel();
    final token = _inFlight = CancelToken();
    state = const ViewState.loading();
    try {
      final items = await ref
          .read(rolePlayRepositoryProvider)
          .fetchRoles(cancelToken: token);
      if (!ref.mounted || token.isCancelled) return;
      state = items.isEmpty
          ? const ViewState.empty()
          : ViewState.success(items);
    } on RolePlayRequestCancelled {
      // Disposed or superseded.
    } on AppError catch (error) {
      if (!ref.mounted || token.isCancelled) return;
      state = ViewState.error(
        message: error.message,
        retryable: error.isRetryable,
      );
    }
  }
}

// ------------------------------------------------------------------ session

sealed class RolePlayState {
  const RolePlayState();
}

final class RolePlayStarting extends RolePlayState {
  const RolePlayStarting();
}

final class RolePlayFailed extends RolePlayState {
  const RolePlayFailed({required this.message, required this.retryable});

  final String message;
  final bool retryable;
}

/// A session on screen. [pendingOption] is the choice being sent, or the one
/// whose answer was lost ([error] set, same key on retry). [lastXp] is the XP
/// the latest decision awarded, as the server reported it.
@immutable
final class RolePlayReady extends RolePlayState {
  const RolePlayReady({
    required this.session,
    this.pendingOption,
    this.sending = false,
    this.error,
    this.lastXp = 0,
  });

  final RolePlaySession session;
  final String? pendingOption;
  final bool sending;
  final AppError? error;
  final int lastXp;
}

final rolePlaySessionProvider = NotifierProvider.autoDispose
    .family<RolePlaySessionController, RolePlayState, String>(
      RolePlaySessionController.new,
    );

class RolePlaySessionController extends Notifier<RolePlayState> {
  RolePlaySessionController(this.scenarioId);

  final String scenarioId;

  String? _key;

  @override
  RolePlayState build() => const RolePlayStarting();

  /// Starts the scenario's session, or resumes the active one.
  Future<void> start() async {
    state = const RolePlayStarting();
    try {
      final session = await ref
          .read(rolePlayRepositoryProvider)
          .start(scenarioId);
      if (!ref.mounted) return;
      state = RolePlayReady(session: session);
    } on RolePlayRequestCancelled {
      // Nothing to tell.
    } on AppError catch (error) {
      if (!ref.mounted) return;
      state = RolePlayFailed(
        message: error.message,
        retryable: error.isRetryable,
      );
    }
  }

  /// Takes the session a written decision left (its score or steps may differ).
  void adopt(RolePlaySession session) {
    final ready = state;
    if (ready is RolePlayReady && ready.session.id == session.id) {
      state = RolePlayReady(session: session, lastXp: ready.lastXp);
    }
  }

  /// Takes [optionId]. A second tap while one is in flight does nothing.
  Future<void> choose(String optionId) async {
    final ready = state;
    if (ready is! RolePlayReady || ready.sending || ready.session.isCompleted) {
      return;
    }
    if (ready.pendingOption != optionId || _key == null) {
      _key = ref.read(rolePlayKeyProvider)();
    }
    final key = _key!;
    state = RolePlayReady(
      session: ready.session,
      pendingOption: optionId,
      sending: true,
    );
    try {
      final decision = await ref
          .read(rolePlayRepositoryProvider)
          .decide(sessionId: ready.session.id, optionId: optionId, key: key);
      if (!ref.mounted) return;
      _key = null;
      state = RolePlayReady(
        session: decision.session,
        lastXp: decision.xpAwarded,
      );
    } on RolePlayRequestCancelled {
      // Nothing to tell.
    } on AppError catch (error) {
      if (!ref.mounted) return;
      // A refusal cannot succeed with this key; only a lost answer keeps it.
      if (!error.isRetryable) _key = null;
      state = RolePlayReady(
        session: ready.session,
        pendingOption: error.isRetryable ? optionId : null,
        error: error,
      );
    }
  }
}
