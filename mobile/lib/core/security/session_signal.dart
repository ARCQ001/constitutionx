/// Forced sign-out — ADR 0011 (Mobile, D17); REQ-FE-006.
///
/// When the server refuses a refresh, the session is over: the network layer
/// clears the credentials and says so here, and the auth state listens and
/// returns to sign-in. A signal carries nothing, so it cannot leak a
/// credential: the only reason it is ever sent is that refusal.
library;

import 'dart:async';

import 'package:flutter_riverpod/flutter_riverpod.dart';

class SessionSignal {
  final _signOuts = StreamController<void>.broadcast();

  /// One event each time the server ends the session.
  Stream<void> get signOuts => _signOuts.stream;

  void forceSignOut() => _signOuts.add(null);

  Future<void> close() => _signOuts.close();
}

final sessionSignalProvider = Provider<SessionSignal>((ref) {
  final signal = SessionSignal();
  ref.onDispose(signal.close);
  return signal;
});
