/// Role Play repository contract — REQ-FE-001; section 19, section 9.5.
///
/// Every call returns an entity or throws `AppError`. A decision is sent with
/// a key the caller keeps for retries of the same choice, so a repeat returns
/// the original result instead of a second step (REQ-API-009).
library;

import 'package:dio/dio.dart';

import 'role_play.dart';

abstract interface class RolePlayRepository {
  /// The served (verified) roles with their powers and limits. Throws `AppError`.
  Future<List<RolePlayRole>> fetchRoles({CancelToken? cancelToken});

  /// The served scenarios. Throws `AppError`.
  Future<List<RolePlayScenario>> fetchScenarios({CancelToken? cancelToken});

  /// Starts a session for [scenarioId], or resumes the active one.
  Future<RolePlaySession> start(String scenarioId);

  /// One of the caller's sessions.
  Future<RolePlaySession> fetchSession(String sessionId);

  /// Assesses a written [text] decision in [sessionId] under idempotency [key]
  /// (proposed contract; called only when the session offers it).
  Future<RolePlayAssessed> assessDecision({
    required String sessionId,
    required String text,
    required String key,
  });

  /// Takes [optionId] in [sessionId] under idempotency [key].
  Future<RolePlayDecision> decide({
    required String sessionId,
    required String optionId,
    required String key,
  });
}

final class RolePlayRequestCancelled implements Exception {
  const RolePlayRequestCancelled();
}
