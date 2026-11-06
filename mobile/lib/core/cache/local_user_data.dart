/// One user's data on this device — REQ-CACHE-007, REQ-CACHE-010.
///
/// What a session's end does to the local queue:
///
/// - **Explicit sign-out or account deletion** purges everything the user owns
///   here (REQ-CACHE-010). Unsynced work is counted first, so the screen can
///   say what would be discarded before the user confirms (REQ-CACHE-007:
///   never silently).
/// - **An expired session** (a refused refresh, or "Sign in" after expiry) is
///   not a logout: the user's queued work stays, owned by them, and is sent
///   when they sign in again. It is never sent under another user's session.
/// - **Signing in as a different account** discards other accounts' items
///   only after the user confirms it, and before the new session is held
///   (see `account_switch.dart`). The same account signing back in keeps its
///   own items.
///
/// `bootstrap` provides [DatabaseLocalUserData]; the default does nothing, so
/// code that never opens a database (some unit tests) is unaffected.
library;

import 'package:flutter_riverpod/flutter_riverpod.dart';

import 'app_database.dart';

abstract interface class LocalUserData {
  /// Removes every row [owner] has on this device.
  Future<void> purge(String owner);

  /// How many of [owner]'s items have not reached the server, kept current.
  Stream<int> watchUnsynced(String owner);

  /// How many items belong to accounts other than [owner] (every account,
  /// when [owner] is null).
  Future<int> countOthers(String? owner);

  /// Removes every item of accounts other than [owner]; [owner]'s stay.
  Future<void> purgeOthers(String? owner);
}

class DatabaseLocalUserData implements LocalUserData {
  const DatabaseLocalUserData(this._db);

  final AppDatabase _db;

  @override
  Future<void> purge(String owner) => _db.purgeOwner(owner);

  @override
  Stream<int> watchUnsynced(String owner) => _db.watchPendingCount(owner);

  @override
  Future<int> countOthers(String? owner) => _db.pendingCountExcept(owner);

  @override
  Future<void> purgeOthers(String? owner) => _db.purgeAllExcept(owner);
}

class _NoLocalUserData implements LocalUserData {
  const _NoLocalUserData();

  @override
  Future<void> purge(String owner) async {}

  @override
  Stream<int> watchUnsynced(String owner) => Stream.value(0);

  @override
  Future<int> countOthers(String? owner) async => 0;

  @override
  Future<void> purgeOthers(String? owner) async {}
}

final localUserDataProvider = Provider<LocalUserData>(
  (ref) => const _NoLocalUserData(),
);

/// How much of [owner]'s work is unsynced, read now: 0 without an owner (no
/// row can be theirs), null when the database cannot be read.
Future<int?> unsyncedNow(LocalUserData data, String? owner) async {
  if (owner == null) return 0;
  try {
    return await data.watchUnsynced(owner).first;
  } on Exception {
    return null;
  }
}

/// The sign-out confirmation's message, saying what would be discarded first
/// (REQ-CACHE-007, REQ-CACHE-010). Unsynced work counts both queued progress
/// and quiz answers still waiting for their result. When the count is unknown
/// ([unsynced] null) the warning is given anyway, never omitted.
String signOutMessage(int? unsynced) => switch (unsynced) {
  0 => "You'll need to sign in again to use ConstitutionX.",
  null =>
    "You'll need to sign in again to use ConstitutionX. Any progress or quiz "
        "answers on this device that haven't synced yet will be discarded if "
        'you sign out now.',
  final count =>
    "You'll need to sign in again to use ConstitutionX. "
        "${count == 1 ? '1 update' : '$count updates'} on this device "
        "haven't synced yet (progress or quiz answers) and will be discarded "
        'if you sign out now.',
};
