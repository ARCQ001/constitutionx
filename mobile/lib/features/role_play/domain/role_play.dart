/// Role Play entities — section 19 (REQ-RP-003 to 015), ADR 0015.
///
/// What the server serves, as served. An option carries only its title and
/// action; its outcome arrives as a [RolePlayStep] after it is chosen
/// (REQ-RP-006). The session score is the server's: the app never computes or
/// changes a score, a status or XP (section 6).
library;

import 'package:flutter/foundation.dart';

import '../../../shared/models/citation.dart';
import 'role_play_assessment.dart';

enum OutcomeStatus {
  permitted,
  prohibited,
  conditional;

  static OutcomeStatus? fromApi(String value) => switch (value) {
    'permitted' => permitted,
    'prohibited' => prohibited,
    'conditional' => conditional,
    _ => null,
  };

  String get label => switch (this) {
    permitted => 'Permitted',
    prohibited => 'Prohibited',
    conditional => 'Conditional',
  };
}

enum SessionStatus {
  active,
  completed,
  abandoned;

  static SessionStatus? fromApi(String value) => switch (value) {
    'active' => active,
    'completed' => completed,
    'abandoned' => abandoned,
    _ => null,
  };
}

@immutable
class RolePlayScenario {
  const RolePlayScenario({
    required this.id,
    required this.roleName,
    required this.title,
    required this.description,
  });

  final String id;
  final String roleName;
  final String? title;
  final String? description;

  String get displayTitle => title ?? 'Untitled scenario';
}

@immutable
class RolePlayOption {
  const RolePlayOption({
    required this.id,
    required this.title,
    required this.action,
  });

  final String id;
  final String? title;
  final String? action;
}

@immutable
class RolePlayNode {
  const RolePlayNode({
    required this.id,
    required this.situation,
    required this.isTerminal,
    required this.options,
  });

  final String id;
  final String? situation;
  final bool isTerminal;
  final List<RolePlayOption> options;
}

/// One decision taken, as it was shown when taken (the server's snapshot).
@immutable
class RolePlayStep {
  const RolePlayStep({
    required this.id,
    required this.optionTitle,
    required this.status,
    required this.explanation,
    required this.consequence,
    required this.citations,
    required this.scoreDelta,
    this.isWritten = false,
    this.assessment,
  });

  final String id;
  final String? optionTitle;
  final OutcomeStatus? status;
  final String? explanation;
  final String? consequence;
  final List<Citation> citations;
  final int? scoreDelta;

  /// A written decision's step (ADR 0018): [status] is null and [assessment]
  /// is what was shown.
  final bool isWritten;
  final DecisionAssessment? assessment;
}

@immutable
class RolePlaySession {
  const RolePlaySession({
    required this.id,
    required this.scenario,
    required this.status,
    required this.score,
    required this.currentNode,
    required this.steps,
    required this.notice,
    required this.scoreMeaning,
    this.customDecisions = false,
    this.summary,
  });

  final String id;
  final RolePlayScenario scenario;
  final SessionStatus status;
  final int score;
  final RolePlayNode? currentNode;
  final List<RolePlayStep> steps;

  /// REQ-RP-009 and REQ-RP-015, worded by the server.
  final String notice;
  final String scoreMeaning;

  /// Whether this session accepts a written decision (proposed contract; an
  /// absent key means no). Shown only when the server says so.
  final bool customDecisions;

  /// A completed session's summary (ADR 0018), when the server sends one.
  final SessionSummary? summary;

  bool get isCompleted => status == SessionStatus.completed;
}

@immutable
class RolePlayDecision {
  const RolePlayDecision({
    required this.step,
    required this.session,
    required this.xpAwarded,
    required this.replayed,
  });

  final RolePlayStep step;
  final RolePlaySession session;
  final int xpAwarded;
  final bool replayed;
}

/// One power or one limit of a role, as reviewed: what it is and the Articles
/// it rests on (section 19; `GET /role-play/roles`).
@immutable
class RoleAuthority {
  const RoleAuthority({
    required this.title,
    required this.description,
    required this.articleRefs,
    this.kind,
    this.holder,
    this.requires,
  });

  final String title;
  final String description;
  final List<String> articleRefs;

  /// Optional profile extension (proposed; absent in today's records):
  /// `power`, `responsibility`, `limit`, `prohibited`, `requires_approval` or
  /// `who_holds`.
  final String? kind;

  /// Who holds it: `individual_office`, `council_of_ministers`, `president`,
  /// `parliament` or `constitution`.
  final String? holder;

  /// The authority, approval or procedure a decision needs.
  final String? requires;
}

/// A verified role to learn before acting in it: its constitutional basis,
/// its powers and its limits. Nothing here is computed by the app.
@immutable
class RolePlayRole {
  const RolePlayRole({
    required this.id,
    required this.name,
    required this.description,
    required this.constitutionalBasis,
    required this.powers,
    required this.limitations,
  });

  final String id;
  final String name;
  final String? description;
  final String? constitutionalBasis;
  final List<RoleAuthority> powers;
  final List<RoleAuthority> limitations;
}

/// A written decision's result with the session it leaves.
@immutable
class RolePlayAssessed {
  const RolePlayAssessed({
    required this.assessment,
    required this.emergency,
    required this.session,
    required this.replayed,
  });

  /// Null for an emergency: the help message leads and nothing is recorded.
  final DecisionAssessment? assessment;
  final String? emergency;
  final RolePlaySession session;
  final bool replayed;
}
