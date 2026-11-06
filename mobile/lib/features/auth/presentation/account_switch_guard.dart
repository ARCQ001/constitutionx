/// Where the account-switch question is asked — REQ-CACHE-007, REQ-CACHE-010.
///
/// Wraps the screens that sign in (sign-in, with its restore offer, and
/// registration). While one is on screen it can show the question that
/// [AdmitSession] asks; when it goes away an open question is answered
/// "cancel", so nothing is discarded without the user's say.
library;

import 'package:flutter/widgets.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../../shared/components/app_overlays.dart';
import '../application/account_switch.dart';

class AccountSwitchGuard extends ConsumerStatefulWidget {
  const AccountSwitchGuard({required this.child, super.key});

  final Widget child;

  @override
  ConsumerState<AccountSwitchGuard> createState() => _AccountSwitchGuardState();
}

class _AccountSwitchGuardState extends ConsumerState<AccountSwitchGuard> {
  late final AccountSwitchPrompt _prompt;

  @override
  void initState() {
    super.initState();
    _prompt = ref.read(accountSwitchPromptProvider.notifier)..attach();
  }

  @override
  void dispose() {
    _prompt.detach();
    super.dispose();
  }

  Future<void> _ask(int unsynced) async {
    final discard = await AppDialog.show(
      context,
      title: 'Switch account?',
      message: accountSwitchMessage(unsynced),
      confirmLabel: 'Discard and sign in',
      cancelLabel: 'Cancel',
      isDestructive: true,
    );
    _prompt.answer(discard: discard ?? false);
  }

  @override
  Widget build(BuildContext context) {
    ref.listen(accountSwitchPromptProvider, (previous, next) {
      if (next != null && previous == null) _ask(next);
    });
    return widget.child;
  }
}
