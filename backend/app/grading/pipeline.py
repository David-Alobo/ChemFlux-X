"""Grade a submitted structure against a question's answer key.

Order of checks:
  1. parse / sanitise              -> invalid structures get feedback, score 0
  2. exact match (InChIKey)        -> full marks
  3. consistency with the data     -> partial credit with specific feedback
       formula, 13C environments, 1H environments, required fragments
       (the MS molecular ion is reported but carries no weight; see _consistency_checks)
  4. passes everything but is not the key -> flagged for instructor review
"""

from functools import lru_cache

from pydantic import BaseModel

from app.grading import chem
from app.grading.answer_key import AnswerKey


class Check(BaseModel):
    id: str
    label: str
    passed: bool
    weight: float
    feedback: str = ""


class GradeResult(BaseModel):
    score: float
    correct: bool
    needs_review: bool = False
    canonical_smiles: str | None = None
    inchikey: str | None = None
    checks: list[Check] = []
    feedback: list[str] = []


@lru_cache(maxsize=512)
def _accepted_inchikeys(accepted: tuple[str, ...], stereo: str) -> frozenset[str]:
    """The InChIKeys of a key's accepted answers, skipping any that will not parse.

    Cached, because the same answer key is re-read on every attempt at a question.

    An unparseable accepted answer should not reach a student: validate_answer_key makes it an
    error and publish refuses it. If one ever does, skipping it grades the attempt on the
    remaining answers and the consistency checks, so the worst case is "not an exact match"
    rather than a 500 in the middle of someone's assignment.

    Args:
        accepted: The answer key's accepted SMILES, as a tuple so this can be cached.
        stereo: "ignore" or "strict", as the key sets it.

    Returns:
        One InChIKey per answer that parsed.
    """
    keys = set()
    for smiles in accepted:
        try:
            keys.add(chem.inchikey(chem.parse_structure(smiles), stereo))
        except chem.StructureError:
            continue
    return frozenset(keys)


def grade(submission: str, key: AnswerKey) -> GradeResult:
    """Score a submitted structure against a question's answer key.

    An accepted answer scores 1.0. Anything else is scored on the consistency checks, as the
    fraction of available weight it passed, times the key's partial_cap. Weight is normalised
    over the checks that ran, so a key that records no 13C count does not quietly lose marks.

    Args:
        submission: The student's structure, as SMILES or a MOL block.
        key: The question's answer key.

    Returns:
        The score, the checks behind it, and the feedback to show the student. An
        unparseable submission scores 0.0 with the parse error as its only feedback.
    """
    try:
        mol = chem.parse_structure(submission)
    except chem.StructureError as exc:
        return GradeResult(score=0.0, correct=False, feedback=[str(exc)])

    smiles = chem.canonical_smiles(mol)
    ikey = chem.inchikey(mol, key.stereo)
    accepted = _accepted_inchikeys(tuple(key.accepted), key.stereo)

    if ikey in accepted:
        return GradeResult(
            score=1.0,
            correct=True,
            canonical_smiles=smiles,
            inchikey=ikey,
            feedback=["Correct: your structure matches the answer."],
        )

    checks = _consistency_checks(mol, key)
    total_w = sum(c.weight for c in checks) or 1.0
    raw = sum(c.weight for c in checks if c.passed) / total_w
    score = round(raw * key.partial_cap, 4)
    all_passed = bool(checks) and all(c.passed for c in checks)

    feedback = [c.feedback for c in checks if not c.passed and c.feedback]
    needs_review = False
    if all_passed and key.allow_alternatives:
        needs_review = True
        feedback = [
            "Your structure is consistent with every check, but it is not the expected answer. "
            "It has been sent to your instructor for review."
        ]
    elif not feedback:
        feedback = ["Not quite. Look at the data again."]

    return GradeResult(
        score=score,
        correct=False,
        needs_review=needs_review,
        canonical_smiles=smiles,
        inchikey=ikey,
        checks=checks,
        feedback=feedback,
    )


def _consistency_checks(mol, key: AnswerKey) -> list[Check]:
    """Check a structure against each fact the answer key records about the data.

    Only the checks the key has data for are returned, so grade() normalises over those.

    Args:
        mol: The student's parsed structure.
        key: The question's answer key.

    Returns:
        One Check per fact, each with the weight it contributes and the feedback to show
        when it fails. The molecular-ion check is always weight 0; see the note at it.
    """
    w = key.weights
    checks: list[Check] = []

    got = chem.normalise_formula(chem.formula(mol))
    want = chem.normalise_formula(key.formula)
    if got == want:
        formula_feedback = ""
    elif chem.parse_formula(got) == chem.parse_formula(want):
        # Same atoms, different charge: say which, because "C2H3O2- is not C2H3O2" reads like
        # a typo. RDKit sums the charge over the atoms, so a charge-separated nitro group is
        # correctly neutral and only a genuinely ionised structure is caught here.
        formula_feedback = (
            f"Your structure has the right atoms but a net charge of "
            f"{chem.formal_charge(mol):+d}; the formula given is {want}."
        )
    else:
        formula_feedback = f"Your structure is {got}, but the formula given is {want}."
    checks.append(
        Check(
            id="formula",
            label="Molecular formula",
            passed=got == want,
            weight=w.get("formula", 0),
            feedback=formula_feedback,
        )
    )

    obs = key.observed
    if obs.c13_signals is not None:
        n = chem.count_carbon_environments(mol)
        checks.append(
            Check(
                id="c13_signals",
                label="13C environments",
                passed=n == obs.c13_signals,
                weight=w.get("c13_signals", 0),
                feedback=f"Your structure has {n} distinct carbon environments; "
                f"the 13C spectrum shows {obs.c13_signals}."
                if n != obs.c13_signals
                else "",
            )
        )

    if obs.h1_signals is not None:
        n = chem.count_proton_environments(mol)
        checks.append(
            Check(
                id="h1_signals",
                label="1H environments",
                passed=n == obs.h1_signals,
                weight=w.get("h1_signals", 0),
                feedback=f"Your structure has {n} distinct proton environments; "
                f"the 1H spectrum shows {obs.h1_signals}."
                if n != obs.h1_signals
                else "",
            )
        )

    if obs.ms_mz is not None:
        m = chem.monoisotopic_mass(mol)
        ok = abs(m - obs.ms_mz) <= obs.ms_tolerance
        # Weight 0, on purpose, whatever the key says. The molecular ion is not independent
        # evidence: validate_answer_key makes it an error for the stated m/z to disagree with
        # the accepted answer's mass, and an error for an accepted answer's formula to differ
        # from the key's, so in any question that can be published "right formula" entails
        # "right mass". Scoring both paid twice for one deduction, and the formula is usually
        # printed in the question stem anyway, so it is not even the student's deduction.
        # The check still runs: a wrong formula earns a wrong mass, and saying so is useful.
        checks.append(
            Check(
                id="ms",
                label="Molecular ion",
                passed=ok,
                weight=0.0,
                feedback=f"Your structure has mass {m:.1f}; the molecular ion is at "
                f"m/z {obs.ms_mz:g}."
                if not ok
                else "",
            )
        )

    if key.required_fragments:
        per = w.get("fragments", 0) / len(key.required_fragments)
        for i, frag in enumerate(key.required_fragments):
            ok = chem.has_fragment(mol, frag.smarts)
            checks.append(
                Check(
                    id=f"fragment_{i}",
                    label=frag.label,
                    passed=ok,
                    weight=per,
                    feedback="" if ok else (frag.feedback or f"Missing feature: {frag.label}."),
                )
            )

    return checks
