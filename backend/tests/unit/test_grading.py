"""Unit tests for the grading pipeline (app.grading.pipeline.grade)."""

import pytest
from rdkit import Chem

from app.grading import AnswerKey, Fragment, ObservedData, grade
from app.samples import SAMPLE_ANSWER_KEY as KEY

ANSWER = "COc1ccc(C(C)=O)cc1"
ESTER_ISOMER = "COC(=O)c1ccc(C)cc1"  # methyl 4-methylbenzoate: same formula/counts/mass
META_ISOMER = "COc1cccc(C(C)=O)c1"


def _checks(result):
    return {c.id: c.passed for c in result.checks}


# --- exact matches -------------------------------------------------------------------------


@pytest.mark.parametrize("smiles", [ANSWER, "CC(=O)c1ccc(OC)cc1", "O=C(C)c1ccc(cc1)OC"])
def test_exact_match_any_smiles_form(smiles):
    r = grade(smiles, KEY)
    assert r.correct and r.score == 1.0
    assert r.checks == []  # no consistency checks needed
    assert r.canonical_smiles and r.inchikey


def test_exact_match_from_molblock():
    assert grade(Chem.MolToMolBlock(Chem.MolFromSmiles(ANSWER)), KEY).correct


def test_any_of_several_accepted_answers():
    key = AnswerKey(accepted=["CCO", "OCC"], formula="C2H6O")
    assert grade("CCO", key).correct


def test_stereo_ignored_by_default():
    key = AnswerKey(accepted=["C[C@H](O)CC"], formula="C4H10O")
    assert grade("CC(O)CC", key).correct
    assert grade("C[C@@H](O)CC", key).correct


def test_stereo_strict():
    key = AnswerKey(accepted=["C[C@H](O)CC"], formula="C4H10O", stereo="strict")
    assert grade("C[C@H](O)CC", key).correct
    wrong = grade("C[C@@H](O)CC", key)
    assert not wrong.correct
    assert _checks(wrong)["formula"]  # right constitution still earns partial credit


# --- invalid input -------------------------------------------------------------------------


@pytest.mark.parametrize("bad", ["", "C1CC", "not a molecule", "C(C)(C)(C)(C)C"])
def test_invalid_structures_score_zero_with_feedback(bad):
    r = grade(bad, KEY)
    assert r.score == 0 and not r.correct and r.feedback
    assert r.canonical_smiles is None and r.checks == []


def test_disconnected_structure_rejected():
    r = grade("CCO.CCO", KEY)
    assert r.score == 0 and "single molecule" in r.feedback[0]


# --- consistency checks and partial credit -------------------------------------------------


def test_isomer_with_matching_counts_gets_targeted_feedback():
    r = grade(ESTER_ISOMER, KEY)
    assert _checks(r) == {
        "formula": True,
        "c13_signals": True,
        "h1_signals": True,
        "ms": True,
        "fragment_0": False,  # ketone
        "fragment_1": True,  # para ring
        "fragment_2": False,  # methoxy on ring
    }
    assert not r.correct and not r.needs_review
    assert any("1675" in f for f in r.feedback)


def test_partial_score_is_weighted_and_capped():
    r = grade(ESTER_ISOMER, KEY)
    w = KEY.weights
    earned = w["formula"] + w["c13_signals"] + w["h1_signals"] + w["fragments"] / 3
    total = sum(w.values())
    assert r.score == pytest.approx(earned / total * KEY.partial_cap, abs=1e-4)


# --- the molecular ion is reported, never scored -------------------------------------------


class TestMolecularIonCarriesNoWeight:
    """The MS check duplicates the formula check and must not be paid for separately.

    validate_answer_key refuses a key whose m/z disagrees with the accepted answer's mass,
    and refuses an accepted answer whose formula differs from the key's. Between them, any
    publishable question has "right formula implies right mass", so weighting both gave two
    rewards for one deduction - and the formula is usually printed in the question anyway.
    """

    def test_the_check_still_runs_and_still_explains_itself(self):
        r = grade("CC(=O)c1ccccc1", KEY)  # acetophenone, C8H8O, M = 120
        ms = next(c for c in r.checks if c.id == "ms")
        assert not ms.passed
        assert "m/z 150" in ms.feedback

    def test_but_it_is_worth_nothing(self):
        for smiles in (ESTER_ISOMER, META_ISOMER, "CC(=O)c1ccccc1", "CCCCCCCCC"):
            ms = next(c for c in grade(smiles, KEY).checks if c.id == "ms")
            assert ms.weight == 0.0, smiles

    def test_the_default_key_no_longer_offers_an_ms_weight(self):
        assert "ms" not in AnswerKey(accepted=[ANSWER], formula="C9H10O2").weights

    def test_an_ms_weight_stored_on_an_older_key_is_ignored(self):
        """Keys written before this change still carry "ms": 0.1 in their JSON."""
        plain = AnswerKey(
            accepted=[ANSWER],
            formula="C9H10O2",
            observed=ObservedData(c13_signals=7, ms_mz=150.0681),
        )
        legacy = plain.model_copy(
            update={"weights": {**plain.weights, "ms": 0.9}},
        )
        assert grade(META_ISOMER, legacy).score == pytest.approx(grade(META_ISOMER, plain).score)

    def test_mass_alone_earns_nothing_when_the_formula_is_wrong(self):
        """C8H14O2 and C9H10O2 are 8 mDa apart: a nominal-mass key cannot tell them apart."""
        key = AnswerKey(
            accepted=[ANSWER],
            formula="C9H10O2",
            observed=ObservedData(ms_mz=150.0, ms_tolerance=0.5),
        )
        r = grade("CCCCCCC(=O)OC", key)  # methyl heptanoate, C8H16O2, M = 144 - fails both
        by_id = {c.id: c for c in r.checks}
        assert not by_id["formula"].passed
        assert r.score == 0.0


def test_meta_isomer_fails_symmetry_checks():
    r = grade(META_ISOMER, KEY)
    by_id = {c.id: c for c in r.checks}
    assert not by_id["c13_signals"].passed
    assert "9 distinct carbon environments" in by_id["c13_signals"].feedback
    assert not by_id["h1_signals"].passed
    assert by_id["formula"].passed and by_id["ms"].passed


def test_wrong_formula_and_mass_feedback():
    r = grade("CC(=O)c1ccccc1", KEY)  # acetophenone, C8H8O, M = 120
    by_id = {c.id: c for c in r.checks}
    assert "C8H8O" in by_id["formula"].feedback
    assert "m/z 150" in by_id["ms"].feedback


def test_completely_wrong_structure_scores_low_but_not_negative():
    r = grade("CCCCCCCCC", KEY)
    assert 0 <= r.score < 0.2


@pytest.mark.parametrize("smiles", [ESTER_ISOMER, META_ISOMER, "CCCCCCCCC", "CC(=O)c1ccccc1"])
def test_score_never_exceeds_cap_without_exact_match(smiles):
    assert grade(smiles, KEY).score <= KEY.partial_cap


def test_checks_skipped_when_observed_data_absent():
    key = AnswerKey(accepted=[ANSWER], formula="C9H10O2")  # no observed data, no fragments
    r = grade(META_ISOMER, key)
    assert [c.id for c in r.checks] == ["formula"]


def test_fragment_without_custom_feedback_uses_label():
    key = AnswerKey(
        accepted=[ANSWER],
        formula="C9H10O2",
        required_fragments=[Fragment(smarts="[#6][CX3](=O)[#6]", label="Ketone")],
    )
    r = grade(ESTER_ISOMER, key)
    assert "Missing feature: Ketone." in r.feedback


def test_generic_feedback_when_failed_checks_have_no_message():
    key = AnswerKey(accepted=[ANSWER], formula="C9H10O2", weights={"formula": 1.0})
    # Passes formula, nothing else checked, but allow_alternatives off -> plain "not quite".
    key = key.model_copy(update={"allow_alternatives": False})
    r = grade(META_ISOMER, key)
    assert r.feedback == ["Not quite. Look at the data again."]


# --- alternative structures ----------------------------------------------------------------


def test_consistent_alternative_is_flagged_for_review():
    key = AnswerKey(
        accepted=[ANSWER],
        formula="C9H10O2",
        observed=ObservedData(c13_signals=7, h1_signals=4, ms_mz=150),
    )
    r = grade(ESTER_ISOMER, key)
    assert not r.correct and r.needs_review
    assert r.score == pytest.approx(key.partial_cap)
    assert "instructor" in r.feedback[0]


def test_alternatives_not_flagged_when_disabled():
    key = AnswerKey(
        accepted=[ANSWER],
        formula="C9H10O2",
        observed=ObservedData(c13_signals=7, h1_signals=4, ms_mz=150),
        allow_alternatives=False,
    )
    r = grade(ESTER_ISOMER, key)
    assert not r.needs_review and r.score == pytest.approx(key.partial_cap)


def test_ms_tolerance():
    key = AnswerKey(
        accepted=[ANSWER],
        formula="C9H10O2",
        observed=ObservedData(ms_mz=150.0681, ms_tolerance=0.001),
    )
    ok = grade(ESTER_ISOMER, key)  # same exact mass
    assert _checks(ok)["ms"]
    key_off = key.model_copy(update={"observed": ObservedData(ms_mz=150.2, ms_tolerance=0.01)})
    assert not _checks(grade(ESTER_ISOMER, key_off))["ms"]


# --- an answer key that should never have shipped ------------------------------------------


class TestUnparseableAcceptedAnswer:
    """validate_answer_key makes an unparseable accepted answer an error and publish refuses
    it, so one reaches grade() only through a draft or a row written straight to the database.
    When it does happen it must not take the student's attempt down with it: a 500 part way
    through an assignment is worse than a mark of "not an exact match".
    """

    def test_grading_survives_an_unparseable_accepted_answer(self):
        key = AnswerKey(accepted=["not a molecule"], formula="C2H6O")
        result = grade("CCO", key)
        assert not result.correct  # nothing to match against, so the checks decide
        assert _checks(result)["formula"]

    def test_the_answers_that_do_parse_still_match(self):
        key = AnswerKey(accepted=["not a molecule", "CCO"], formula="C2H6O")
        assert grade("CCO", key).correct

    def test_no_accepted_answer_parses(self):
        key = AnswerKey(accepted=["not a molecule", "C1CC"], formula="C2H6O")
        result = grade("CCO", key)
        assert not result.correct
        assert 0 < result.score <= key.partial_cap

    def test_keys_are_cached_separately(self):
        """The InChIKey set is cached on (accepted, stereo); two keys must not share one."""
        assert grade("CCO", AnswerKey(accepted=["CCO"], formula="C2H6O")).correct
        assert not grade("CCO", AnswerKey(accepted=["CCC"], formula="C3H8")).correct


# --- charge --------------------------------------------------------------------------------


def test_right_atoms_wrong_charge_is_named_as_such():
    key = AnswerKey(accepted=["[Ca]"], formula="Ca")
    check = {c.id: c for c in grade("[Ca+2]", key).checks}["formula"]
    assert not check.passed
    assert "net charge of +2" in check.feedback


def test_a_charge_separated_group_is_not_treated_as_charged():
    key = AnswerKey(accepted=["c1ccccc1[N+](=O)[O-]"], formula="C6H5NO2")
    assert grade("c1ccccc1[N+](=O)[O-]", key).correct
