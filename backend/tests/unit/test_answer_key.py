"""Unit tests for the AnswerKey schema (what gets stored as JSON on each question version)."""

import pytest
from pydantic import ValidationError

from app.grading import AnswerKey
from app.samples import SAMPLE_ANSWER_KEY


def test_defaults():
    key = AnswerKey(accepted=["CCO"], formula="C2H6O")
    assert key.stereo == "ignore"
    assert key.partial_cap == 0.8
    assert key.allow_alternatives is True
    assert key.required_fragments == []
    assert key.observed.ms_tolerance == 0.5
    # No "ms": the molecular ion is reported but never scored, because the formula check
    # already carries that information. See AnswerKey.weights.
    assert set(key.weights) == {"formula", "c13_signals", "h1_signals", "fragments"}
    assert sum(key.weights.values()) == pytest.approx(1.0)


def test_accepted_must_not_be_empty():
    with pytest.raises(ValidationError):
        AnswerKey(accepted=[], formula="C2H6O")


@pytest.mark.parametrize("missing", ["accepted", "formula"])
def test_required_fields(missing):
    data = {"accepted": ["CCO"], "formula": "C2H6O"}
    data.pop(missing)
    with pytest.raises(ValidationError):
        AnswerKey(**data)


def test_stereo_must_be_known_value():
    with pytest.raises(ValidationError):
        AnswerKey(accepted=["CCO"], formula="C2H6O", stereo="sometimes")


def test_json_round_trip():
    data = SAMPLE_ANSWER_KEY.model_dump(mode="json")
    assert AnswerKey.model_validate(data) == SAMPLE_ANSWER_KEY


def test_weights_are_not_shared_between_instances():
    a = AnswerKey(accepted=["CCO"], formula="C2H6O")
    b = AnswerKey(accepted=["CCO"], formula="C2H6O")
    a.weights["formula"] = 99
    assert b.weights["formula"] == 0.2
