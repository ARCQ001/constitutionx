/// Draining the progress-event queue — section 31 (REQ-CACHE-006, REQ-CACHE-007),
/// section 9.6 (spec v3.4 write limits); ADR 0014.
///
/// One drain at a time: a request to drain while one runs is remembered, and
/// the running drain goes round once more when it finishes, so no two workers
/// ever send concurrently and nothing asked for is missed. Each round's
/// [DrainReport] is published once on [reports], tagged with the owner it
/// sent for, however many callers asked for the drain: a result is applied
/// exactly once, and never for another user.
///
/// A drain sends the current owner's due events oldest first, one at a time,
/// each with its stored key and body:
///
/// - confirmed → the row is removed and the result handed on;
/// - transient → counted and postponed by exponential backoff (5 s, doubling,
///   at most 15 minutes), or by the server's `Retry-After` for a 429, and the
///   drain stops (the network or the server needs time). After [maxAttempts]
///   transient failures the event is marked failed and shown, never retried
///   forever. The owner's other waiting events are deferred to the same time
///   (their attempts not counted), so an outage is not retried in a loop;
/// - rejected → marked failed with its error and shown; the drain moves on;
/// - session ended → the drain stops; the events wait for their owner.
///
/// The owner is checked before every send, and the network layer refuses any
/// request whose owner is not the current session's: an answer for one user
/// is never applied for another.
library;

import 'dart:async';

import '../../../core/errors/app_error.dart';
import '../../../core/network/retry_after.dart';
import '../../../core/security/session_owner.dart';
import '../data/progress_queue_store.dart';
import '../domain/progress.dart';
import '../domain/progress_repository.dart';

/// What one drain did, for the screens and for scheduling the next one.
class DrainReport {
  const DrainReport({
    required this.owner,
    required this.results,
    required this.nextWake,
    required this.stoppedBy,
  });

  /// Whose events were sent; null when there was no session.
  final String? owner;

  /// Confirmed answers, in send order.
  final List<ProgressEventResult> results;

  /// When the earliest waiting event becomes due, if one is waiting.
  final DateTime? nextWake;

  /// Why the drain stopped early, if it did.
  final AppError? stoppedBy;
}

class ProgressSync {
  ProgressSync({
    required ProgressQueueStore store,
    required ProgressRepository repository,
    required SessionOwner owner,
    DateTime Function()? clock,
  }) : _store = store,
       _repository = repository,
       _owner = owner,
       _clock = clock ?? DateTime.now;

  static const maxAttempts = 8;
  static const baseBackoff = Duration(seconds: 5);
  static const maxBackoff = Duration(minutes: 15);

  final ProgressQueueStore _store;
  final ProgressRepository _repository;
  final SessionOwner _owner;
  final DateTime Function() _clock;

  Future<void>? _running;
  bool _again = false;
  final _reports = StreamController<DrainReport>.broadcast(sync: true);

  /// One report per drain round, delivered as the round ends.
  Stream<DrainReport> get reports => _reports.stream;

  Future<void> close() => _reports.close();

  /// Whether a drain is running now.
  bool get isDraining => _running != null;

  /// Drains, or joins the drain already running (which will go round once
  /// more for this request). Completes when the drain has ended; its results
  /// arrive on [reports].
  Future<void> drain() {
    final running = _running;
    if (running != null) {
      _again = true;
      return running;
    }
    final run = _drainRepeatedly();
    _running = run;
    run.whenComplete(() {
      _running = null;
      // Asked for after the last round began: one more drain.
      if (_again) {
        _again = false;
        unawaited(drain());
      }
    }).ignore();
    return run;
  }

  Future<void> _drainRepeatedly() async {
    _publish(await _drainOnce());
    while (_again) {
      _again = false;
      _publish(await _drainOnce());
    }
  }

  void _publish(DrainReport report) {
    if (!_reports.isClosed) _reports.add(report);
  }

  Future<DrainReport> _drainOnce() async {
    final owner = _owner();
    if (owner == null) {
      return const DrainReport(
        owner: null,
        results: [],
        nextWake: null,
        stoppedBy: null,
      );
    }
    final results = <ProgressEventResult>[];
    AppError? stoppedBy;
    while (true) {
      if (_owner() != owner) break; // the session changed: stop at once
      final event = await _store.nextDue(owner, _clock());
      if (event == null) break;
      final outcome = await _repository.sendEvent(
        key: event.idempotencyKey,
        payload: event.payload,
        owner: owner,
      );
      final stop = await _settle(event, outcome, results);
      if (stop != null) {
        stoppedBy = stop;
        break;
      }
    }
    return DrainReport(
      owner: owner,
      results: results,
      nextWake: await _store.nextWake(owner),
      stoppedBy: stoppedBy,
    );
  }

  /// Records how [event]'s send ended; returns why to stop, if the drain must.
  Future<AppError?> _settle(
    QueuedEvent event,
    SendOutcome outcome,
    List<ProgressEventResult> results,
  ) async {
    switch (outcome) {
      case SendConfirmed(:final result):
        await _store.remove(event.rowId);
        results.add(result);
        return null;
      case SendRejected(:final error):
        await _store.markFailed(event.rowId, error.code.name);
        return null;
      case SendSessionEnded():
        return const AppError(AppErrorCode.authSessionExpired);
      case SendTransient(:final error, :final retryAfter):
        final attempts = event.attempts + 1;
        if (attempts >= maxAttempts) {
          await _store.markFailed(event.rowId, error.code.name);
        } else {
          final limited = error.code == AppErrorCode.rateLimited;
          final wait = limited
              ? retryAfter ?? defaultRetryAfter
              : backoff(attempts);
          final until = _clock().add(wait);
          await _store.postpone(event.rowId, until: until, attempts: attempts);
          // The server's own wait binds every event, even a manual retry.
          if (limited) await _store.throttle(event.ownerOf, until);
          // The others wait too: the failure is the network's or the server's,
          // so trying them now would only fail the same way.
          await _store.deferWaiting(event.ownerOf, until);
        }
        return error;
    }
  }

  /// The wait after the [attempts]th transient failure: 5 s, 10 s, 20 s, …,
  /// at most 15 minutes.
  static Duration backoff(int attempts) {
    final factor = 1 << (attempts - 1).clamp(0, 20);
    final wait = baseBackoff * factor;
    return wait > maxBackoff ? maxBackoff : wait;
  }
}
