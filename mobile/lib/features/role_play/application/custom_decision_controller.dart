/// A written Role Play decision — section 19 with the Scenario Engine (proposed
/// contract). One assessment at a time per session.
///
/// The `Idempotency-Key` is made once per written decision and kept while that
/// text's answer is lost, so "Try again" never records a second assessment. New
/// or edited text gets a new key. The verdict and the score are the server's.
library;

import 'package:flutter/foundation.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../../core/errors/app_error.dart';
import '../domain/role_play_assessment.dart';
import '../domain/role_play_repository.dart';
import 'role_play_controllers.dart';

@immutable
sealed class CustomDecisionState {
  const CustomDecisionState();
}

final class CustomDecisionIdle extends CustomDecisionState {
  const CustomDecisionIdle();
}

final class CustomDecisionSending extends CustomDecisionState {
  const CustomDecisionSending();
}

final class CustomDecisionAssessed extends CustomDecisionState {
  const CustomDecisionAssessed(this.assessment);

  final DecisionAssessment assessment;
}

/// The text described an emergency: the help message leads; nothing recorded.
final class CustomDecisionEmergency extends CustomDecisionState {
  const CustomDecisionEmergency(this.message);

  final String message;
}

final class CustomDecisionFailed extends CustomDecisionState {
  const CustomDecisionFailed(this.error);

  final AppError error;
}

/// Keyed by `(sessionId, scenarioId)`.
final customDecisionProvider = NotifierProvider.autoDispose
    .family<CustomDecisionController, CustomDecisionState, (String, String)>(
      CustomDecisionController.new,
    );

class CustomDecisionController extends Notifier<CustomDecisionState> {
  CustomDecisionController(this.ids);

  final (String, String) ids;

  String? _key;
  String? _keyText;
  bool _kept = false;

  /// The text being written. Kept here, not in the card: the card lives in a lazy list
  /// and is rebuilt when scrolled back, which must not lose the text or an answer.
  String draft = '';

  @override
  CustomDecisionState build() => const CustomDecisionIdle();

  /// From the first keystroke or submission on, the decision outlives its card for the
  /// rest of the session, so a scroll or a rebuild during a request cannot drop the
  /// typed text, the request key or the server's answer.
  void _keepAlive() {
    if (_kept) return;
    _kept = true;
    ref.keepAlive();
  }

  void updateDraft(String text) {
    if (text.isNotEmpty) _keepAlive();
    draft = text;
  }

  Future<void> submit(String raw) async {
    final text = raw.trim();
    if (text.isEmpty || state is CustomDecisionSending) return;
    _keepAlive();
    if (_key == null || _keyText != text) {
      _key = ref.read(rolePlayKeyProvider)();
      _keyText = text;
    }
    final key = _key!;
    final (sessionId, scenarioId) = ids;
    state = const CustomDecisionSending();
    try {
      final assessed = await ref
          .read(rolePlayRepositoryProvider)
          .assessDecision(sessionId: sessionId, text: text, key: key);
      if (!ref.mounted) return;
      _key = null;
      final assessment = assessed.assessment;
      state = assessment == null
          ? CustomDecisionEmergency(assessed.emergency ?? '')
          : CustomDecisionAssessed(assessment);
      ref
          .read(rolePlaySessionProvider(scenarioId).notifier)
          .adopt(assessed.session);
    } on RolePlayRequestCancelled {
      // Nothing to tell.
    } on AppError catch (error) {
      if (!ref.mounted) return;
      if (!error.isRetryable) _key = null;
      state = CustomDecisionFailed(error);
    }
  }
}
