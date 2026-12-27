"""Two SQL conditions on a case row `c`, shared by the agent and the console so they agree."""

# "Needs review": only the customer's own TEAM, sent since the case last reached the operators.
NEEDS_REVIEW = (
    "c.state='NEEDS_OPS' AND EXISTS(SELECT 1 FROM events e WHERE e.case_id=c.id AND"
    " e.type='escalated' AND e.data->>'trigger'='TEAM' AND e.id > COALESCE((SELECT max(x.id)"
    " FROM events x WHERE x.case_id=c.id AND x.type='case_state' AND"
    " x.data->>'to'='NEEDS_OPS'), 0))")

# A change the customer asked for that no operator has marked as reviewed yet.
OPEN_REVIEW = (
    "EXISTS(SELECT 1 FROM events e WHERE e.case_id=c.id AND e.type='change_request' AND e.id >"
    " COALESCE((SELECT max(x.id) FROM events x WHERE x.case_id=c.id AND"
    " x.type='change_reviewed'), 0))")
