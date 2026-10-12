/// A local write refused because the session that asked for it has ended or
/// changed — REQ-CACHE-010.
///
/// Thrown from inside the write's transaction, so a write that began before a
/// sign-out or account deletion cannot recreate rows after their purge.
library;

class OwnerChanged implements Exception {
  const OwnerChanged();

  @override
  String toString() => 'OwnerChanged';
}
