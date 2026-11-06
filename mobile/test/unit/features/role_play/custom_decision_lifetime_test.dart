// A written decision outlives its card: the card sits in a lazy list, so a scroll or a
// rebuild while the request is in flight must not drop the typed text, the request key
// or the server's answer (1 Nov 2026 defect: the verdict never appeared).

import 'dart:async';

import 'package:constitutionx/core/errors/app_error.dart';
import 'package:constitutionx/features/role_play/application/custom_decision_controller.dart';
import 'package:constitutionx/features/role_play/application/role_play_controllers.dart';
import 'package:constitutionx/features/role_play/domain/role_play_repository.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';

class _SlowRepository implements RolePlayRepository {
  final keys = <String>[];
  Completer<void> gate = Completer<void>();

  @override
  dynamic noSuchMethod(Invocation invocation) {
    if (invocation.memberName == #assessDecision) {
      keys.add(invocation.namedArguments[#key] as String);
      final gate = this.gate;
      return gate.future.then<Never>(
        (_) => throw const AppError(AppErrorCode.offline),
      );
    }
    return super.noSuchMethod(invocation);
  }
}

void main() {
  test(
    'the text, key and answer survive the card being disposed mid-request',
    () async {
      final repository = _SlowRepository();
      var made = 0;
      final container = ProviderContainer(
        overrides: [
          rolePlayRepositoryProvider.overrideWithValue(repository),
          rolePlayKeyProvider.overrideWithValue(() => 'key-${made++}'),
        ],
      );
      addTearDown(container.dispose);
      const ids = ('session-1', 'scenario-1');

      // The card is on screen: it listens, the user types and submits.
      final card = container.listen(customDecisionProvider(ids), (_, _) {});
      final decision = container.read(customDecisionProvider(ids).notifier);
      decision.updateDraft('I will advise the President to summon Parliament.');
      final sending = decision.submit(decision.draft);
      expect(
        container.read(customDecisionProvider(ids)),
        isA<CustomDecisionSending>(),
      );

      // The card scrolls out of the lazy list and is disposed before the answer arrives.
      card.close();
      await Future<void>.delayed(Duration.zero);
      repository.gate.complete();
      await sending;

      // A rebuilt card finds the answer (here a retryable error) and the typed text.
      final state = container.read(customDecisionProvider(ids));
      expect(state, isA<CustomDecisionFailed>());
      expect(
        container.read(customDecisionProvider(ids).notifier).draft,
        'I will advise the President to summon Parliament.',
      );

      // "Try again" reuses the same request key, so no second assessment is recorded.
      repository.gate = Completer<void>()..complete();
      await container
          .read(customDecisionProvider(ids).notifier)
          .submit(decision.draft);
      expect(repository.keys, ['key-0', 'key-0']);
    },
  );
}
