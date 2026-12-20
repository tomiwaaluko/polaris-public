import pytest

from analysis.optimization import route_on_abstain, verify_replay_fingerprints


def test_routing_replay_uses_only_explicit_abstentions():
    approve = {"case_id": "a", "response": {"decision": "AUTO_STAGE"}}
    abstain = {"case_id": "b", "response": {"decision": "ABSTAIN_ESCALATE"}}
    failed = {"case_id": "c", "response": None}
    fallback = [{"case_id": key, "response": {"decision": "CLINICIAN_REVIEW"}} for key in "abc"]
    assert route_on_abstain([approve, abstain, failed], fallback) == (
        [approve, fallback[1], failed], [fallback[1]],
    )
    with pytest.raises(ValueError, match="matched unique"):
        route_on_abstain([approve, abstain, failed], fallback[:-1])


def test_replay_rejects_different_fixture_even_if_case_ids_match():
    current = {"fixture_sha256": "dev-v2", "prompt_sha256": "prompt", "schema_sha256": "schema"}
    verify_replay_fingerprints(current, current.copy())
    with pytest.raises(ValueError, match="fixture_sha256"):
        verify_replay_fingerprints(current, {**current, "fixture_sha256": "dev-v1"})
