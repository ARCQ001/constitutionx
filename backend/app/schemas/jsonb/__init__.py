"""JSONB contracts — §11 (REQ-JSN-001, REQ-JSN-002, REQ-JSN-003).

Every JSONB column in §10 is bound to one named model here, which is validated
on every write (``app.db.types.ValidatedJSONB``). The shapes are copied from §11
exactly; adding a key is a specification change, not an implementation detail
(REQ-JSN-003).

Spec v3.4 (migration 0008, ADR 0014) gives ``answer.given_answer`` the
``GivenAnswer`` model and adds ``answer.correct_answer_snapshot`` (``CorrectAnswer``),
so REQ-JSN-001 now holds for all 22 JSONB columns. ``app.db.types.UnspecifiedJSONB``
remains for any future column §11 has not yet specified.
"""
