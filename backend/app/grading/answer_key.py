"""The answer key stored (as JSON) on every question version."""

from typing import Literal

from pydantic import BaseModel, Field


class Fragment(BaseModel):
    """A structural feature the data clearly demands, e.g. a carbonyl seen in the IR."""

    smarts: str
    label: str
    # Shown when the student's structure lacks the fragment. Should hint, not reveal.
    feedback: str = ""


class ObservedData(BaseModel):
    """Facts read off the spectra, used to check a structure that is not the key."""

    c13_signals: int | None = Field(None, description="Distinct 13C environments observed")
    h1_signals: int | None = Field(None, description="Distinct 1H environments observed")
    ms_mz: float | None = Field(None, description="Molecular ion m/z (M+)")
    ms_tolerance: float = Field(0.5, description="Allowed |M - m/z|; 0.5 = nominal mass")


class AnswerKey(BaseModel):
    accepted: list[str] = Field(..., min_length=1, description="Accepted answers as SMILES")
    formula: str = Field(..., description="Molecular formula given to the student, e.g. C9H10O2")
    stereo: Literal["ignore", "strict"] = "ignore"
    observed: ObservedData = ObservedData()
    required_fragments: list[Fragment] = []
    # Weights for partial credit when the structure is not an accepted answer.
    #
    # There is deliberately no "ms" weight. The molecular-ion check cannot earn marks because
    # it carries no information the formula check does not: validate_answer_key refuses a key
    # whose m/z disagrees with the accepted answer's mass, so in any publishable question the
    # right formula implies the right mass. It is still run and still gives feedback; see
    # _consistency_checks. A stored "ms" weight from an older key is ignored.
    #
    # The 0.1 that check used to carry went to the two NMR counts rather than back to the
    # formula: reading the spectra is the skill being assessed, while the formula is usually
    # printed in the question stem and so is not the student's deduction. These are a starting
    # point - an author can reweight any question.
    weights: dict[str, float] = {
        "formula": 0.2,
        "c13_signals": 0.25,
        "h1_signals": 0.2,
        "fragments": 0.35,
    }
    # Highest score a non-matching structure can earn automatically.
    partial_cap: float = 0.8
    # If a non-key structure passes every check, flag it for the instructor as a possible
    # valid alternative instead of silently marking it wrong.
    allow_alternatives: bool = True
