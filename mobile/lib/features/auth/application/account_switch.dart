/// Signing in as a different account — REQ-CACHE-007, REQ-CACHE-010; owner
/// decision (checkpoint close): a switch to another account discards other
/// accounts' local work only after informed confirmation.
///
/// Every sign-in (the form, restoring an account, signing in after
/// registering) ends in [AdmitSession], between the server issuing tokens and
/// this device holding them:
///
/// 1. Count the items on this device that belong to any other account.
/// 2. None: hold the session. The same account signing back in after its
///    session expired keeps its own items.
/// 3. Some: ask, through [AccountSwitchPrompt], whether to discard them. Until
///    the answer, the new tokens exist only in this call: not held, not
///    stored, not used by any request.
/// 4. Cancelled (or nobody on screen to ask): the new tokens are ended on the
///    server with their own access token and dropped; nothing local changes;
///    [AppErrorCode.accountSwitchCancelled].
/// 5. Confirmed: the other accounts' items are removed in one transaction,
///    then the session is held. If removing fails, the tokens are ended and
///    dropped as in 4 and nothing is held: [AppErrorCode.localDataCleanupFailed],
///    and signing in again retries.
///
/// Old-owner work stays inert throughout: with no session, nothing drains;
/// a request already out is refused by its owner mark (AuthInterceptor); and
/// a late local write re-checks its owner inside its own transaction, so it
/// cannot recreate a purged row.
library;

import 'dart:async';

import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../../core/cache/local_user_data.dart';
import '../../../core/errors/app_error.dart';
import '../../../core/security/session_owner.dart';
import '../../../core/security/session_tokens.dart';
import '../../../core/security/token_store.dart';
import '../domain/auth_repository.dart';

/// The account-switch question: what would be lost, before anything is.
String accountSwitchMessage(int unsynced) =>
    'This device has ${unsynced == 1 ? '1 update' : '$unsynced updates'} '
    "from another account that haven't synced yet (progress or quiz "
    'answers). Signing in to a different account discards them for good, '
    "including any quiz attempt still waiting for its result here, whose "
    'result could then no longer be shown on this device. Anything the '
    'server already recorded stays with that account.';

/// Asks the user whether to discard [unsynced] items of other accounts.
typedef ConfirmAccountSwitch = Future<bool> Function(int unsynced);

/// The question waiting for the user: how many items would be discarded, or
/// null when nothing is being asked. A screen that can ask hosts it
/// ([attach]); with no host, the answer is "cancel", never "discard".
final accountSwitchPromptProvider = NotifierProvider<AccountSwitchPrompt, int?>(
  AccountSwitchPrompt.new,
);

class AccountSwitchPrompt extends Notifier<int?> {
  Completer<bool>? _answer;
  int _hosts = 0;

  @override
  int? build() => null;

  /// Shows the question and completes with the user's answer.
  Future<bool> ask(int unsynced) {
    if (_hosts == 0) return Future.value(false);
    _answer?.complete(false);
    final answer = _answer = Completer<bool>();
    state = unsynced;
    return answer.future;
  }

  /// The user's answer to the question shown.
  void answer({required bool discard}) {
    final answer = _answer;
    _answer = null;
    state = null;
    if (answer != null && !answer.isCompleted) answer.complete(discard);
  }

  /// A screen able to show the question appeared.
  void attach() => _hosts++;

  /// That screen went away: an open question is answered "cancel" at once.
  /// The shown question is cleared a moment later, outside the widget tree's
  /// teardown.
  void detach() {
    _hosts--;
    if (_hosts > 0) return;
    _hosts = 0;
    final answer = _answer;
    _answer = null;
    if (answer != null && !answer.isCompleted) answer.complete(false);
    scheduleMicrotask(() {
      if (ref.mounted && _answer == null) state = null;
    });
  }
}

/// Holds a newly issued session, after any account switch is confirmed and
/// its cleanup has succeeded (see the library note).
class AdmitSession {
  const AdmitSession({
    required AuthRepository repository,
    required ActiveSession session,
    required LocalUserData localData,
    required ConfirmAccountSwitch confirm,
  }) : _repository = repository,
       _session = session,
       _localData = localData,
       _confirm = confirm;

  final AuthRepository _repository;
  final ActiveSession _session;
  final LocalUserData _localData;
  final ConfirmAccountSwitch _confirm;

  Future<TokenUpdate> call(SessionTokens tokens) async {
    final owner = sessionOwnerOf(tokens);
    final int others;
    try {
      others = await _localData.countOthers(owner);
    } on Exception {
      await _discard(tokens);
      throw const AppError(AppErrorCode.localDataCleanupFailed);
    }
    if (others > 0) {
      bool confirmed;
      try {
        confirmed = await _confirm(others);
      } on Exception {
        confirmed = false;
      }
      if (!confirmed) {
        await _discard(tokens);
        throw const AppError(AppErrorCode.accountSwitchCancelled);
      }
      try {
        await _localData.purgeOthers(owner);
      } on Exception {
        await _discard(tokens);
        throw const AppError(AppErrorCode.localDataCleanupFailed);
      }
    }
    return _session.start(tokens);
  }

  /// Ends tokens that were never held: on the server if it answers, and here
  /// by never keeping them.
  Future<void> _discard(SessionTokens tokens) async {
    try {
      await _repository.discard(tokens);
    } on AppError {
      // Offline or refused: they were never stored, and expire on their own.
    }
  }
}
