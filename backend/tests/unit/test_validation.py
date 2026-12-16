"""Unit tests for publish-time answer-key validation."""

from app.grading import AnswerKey, Fragment, ObservedData, validate_answer_key
from app.samples import SAMPLE_ANSWER_KEY as KEY

ANSWER = "COc1ccc(C(C)=O)cc1"


def test_sample_key_validates_cleanly():
    report = validate_answer_key(KEY)
    assert report.ok and report.errors == [] and report.warnings == []
    assert report.computed["dbe"] == 5
    info = report.computed["accepted"][0]
    assert info["formula"] == "C9H10O2"
    assert info["c13_environments"] == 7
    assert info["h1_environments"] == 4
    assert abs(info["monoisotopic_mass"] - 150.068) < 1e-3


def test_formula_mismatch_is_an_error():
    report = validate_answer_key(KEY.model_copy(update={"formula": "C9H12O2"}))
    assert not report.ok
    assert any("not C9H12O2" in e for e in report.errors)


def test_formula_written_in_any_order_is_fine():
    report = validate_answer_key(KEY.model_copy(update={"formula": "O2H10C9"}))
    assert report.ok


def test_unparseable_answer_is_an_error_but_others_still_checked():
    key = AnswerKey(accepted=["C1CC", ANSWER], formula="C9H10O2")
    report = validate_answer_key(key)
    assert not report.ok
    assert any("could not be read" in e for e in report.errors)
    assert len(report.computed["accepted"]) == 1


def test_more_13c_signals_than_environments_is_an_error():
    key = KEY.model_copy(update={"observed": ObservedData(c13_signals=9)})
    report = validate_answer_key(key)
    assert not report.ok and any("13C" in e for e in report.errors)


def test_fewer_13c_signals_is_only_a_warning():
    key = KEY.model_copy(update={"observed": ObservedData(c13_signals=6)})
    report = validate_answer_key(key)
    assert report.ok and any("13C" in w for w in report.warnings)


def test_1h_mismatch_is_a_warning():
    key = KEY.model_copy(update={"observed": ObservedData(h1_signals=5)})
    report = validate_answer_key(key)
    assert report.ok and any("1H" in w for w in report.warnings)


def test_wrong_molecular_ion_is_an_error():
    key = KEY.model_copy(update={"observed": ObservedData(ms_mz=164)})
    report = validate_answer_key(key)
    assert not report.ok and any("MS" in e for e in report.errors)


def test_fragment_absent_from_answer_is_an_error():
    key = KEY.model_copy(
        update={"required_fragments": [Fragment(smarts="C(=O)O[CH3]", label="Methyl ester")]}
    )
    report = validate_answer_key(key)
    assert not report.ok and any("Methyl ester" in e for e in report.errors)


def test_invalid_smarts_is_an_error():
    key = KEY.model_copy(update={"required_fragments": [Fragment(smarts="[C", label="bad")]})
    report = validate_answer_key(key)
    assert not report.ok and any("Invalid SMARTS" in e for e in report.errors)


def test_duplicate_accepted_answers_warn():
    key = AnswerKey(accepted=[ANSWER, "CC(=O)c1ccc(OC)cc1"], formula="C9H10O2")
    report = validate_answer_key(key)
    assert report.ok and any("duplicates" in w for w in report.warnings)


def test_stereoisomers_are_duplicates_only_when_stereo_ignored():
    pair = ["C[C@H](O)CC", "C[C@@H](O)CC"]
    lax = validate_answer_key(AnswerKey(accepted=pair, formula="C4H10O"))
    strict = validate_answer_key(AnswerKey(accepted=pair, formula="C4H10O", stereo="strict"))
    assert any("duplicates" in w for w in lax.warnings)
    assert not any("duplicates" in w for w in strict.warnings)
