/// Learn module detail state — REQ-FE-003, REQ-FE-010; ADR 0013 (A5).
///
/// The `Notifier` layer for one module, keyed by its id and auto-disposed:
/// once the module screen closes nothing listens, the controller goes, and its
/// in-flight request is cancelled with it. An answer that arrives after that,
/// or after a newer load, never writes state.
///
/// There is no Empty here: a module the server does not serve is `notFound`,
/// which no retry can fix. A served module with no linked Article is still a
/// success; the screen says so.
library;

import 'package:dio/dio.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../../core/errors/app_error.dart';
import '../../../shared/models/view_state.dart';
import '../domain/learn_module.dart';
import '../domain/learn_repository.dart';
import 'learn_controller.dart';
import 'learn_use_cases.dart';

final loadLearnModuleProvider = Provider<LoadLearnModule>(
  (ref) => LoadLearnModule(ref.watch(learnRepositoryProvider)),
);

typedef LearnModuleState = ViewState<LearnModuleDetail>;

final learnModuleControllerProvider = NotifierProvider.autoDispose
    .family<LearnModuleController, LearnModuleState, String>(
      LearnModuleController.new,
    );

class LearnModuleController extends Notifier<LearnModuleState> {
  LearnModuleController(this.id);

  /// The module this controller loads. Never rendered (REQ-UIX-002).
  final String id;

  CancelToken? _inFlight;

  @override
  LearnModuleState build() {
    ref.onDispose(() => _inFlight?.cancel());
    return const ViewState.initial();
  }

  /// Loads the module and maps the outcome onto the union.
  Future<void> load() async {
    _inFlight?.cancel();
    final token = _inFlight = CancelToken();
    state = const ViewState.loading();
    try {
      final detail = await ref.read(loadLearnModuleProvider)(
        id,
        cancelToken: token,
      );
      if (!_isCurrent(token)) return;
      state = ViewState.success(detail);
    } on LearnRequestCancelled {
      // Disposed or superseded: there is no one to tell.
    } on AppError catch (error) {
      if (!_isCurrent(token)) return;
      state = ViewState.error(
        message: error.message,
        retryable: error.isRetryable,
      );
    }
  }

  bool _isCurrent(CancelToken token) => ref.mounted && !token.isCancelled;
}
