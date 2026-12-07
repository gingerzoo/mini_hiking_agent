from unittest.mock import Mock

import pytest

import trip_graph


@pytest.mark.parametrize(
    "pending_field, original_question, reply, should_resume",
    [
        ("month", "住云杉山屋，帮我核对背包", "十月", True),
        ("place", "十月去徒步，帮我核对背包", "云杉山屋", True),
        ("place", "十月去徒步，帮我核对背包", "十月", False),
    ],
)
def test_followup_routing(
    monkeypatch, pending_field, original_question, reply, should_resume
):
    classify = Mock(return_value={
        "content": '{"intent":"handbook","selected_route":null}',
    })
    monkeypatch.setattr(trip_graph, "request_deepseek_message", classify)

    result = trip_graph.classify_intent_node({
        "question": reply,
        "pending_gear_question": original_question,
        "pending_gear_field": pending_field,
    })

    if should_resume:
        classify.assert_not_called()
        assert result["intent"] == "gear_plan"
        assert original_question in result["question"]
        assert reply in result["question"]
    else:
        classify.assert_called_once()
        assert result["intent"] == "handbook"

    assert result["pending_gear_question"] is None
    assert result["pending_gear_field"] is None