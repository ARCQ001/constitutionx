"""JSONB contracts — §11 (REQ-JSN-001, REQ-JSN-002, REQ-JSN-003).

Every JSONB column in §10 is bound to one named model here, which is validated
on every write (``app.db.types.ValidatedJSONB``). The shapes are copied from §11
exactly; adding a key is a specification change, not an implementation detail
(REQ-JSN-003).

``answer.given_answer`` is JSONB in §10 but §11 defines no model for it, so it
has none here and refuses every write (``app.db.types.UnspecifiedJSONB``, ADR
0010 conflict C3). REQ-JSN-001 is therefore satisfied for 20 of 21 columns.
"""
