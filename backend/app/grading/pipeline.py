"""Grade a submitted structure against a question's answer key.

Order of checks:
  1. parse / sanitise              -> invalid structures get feedback, score 0
  2. exact match (InChIKey)        -> full marks
  3. consistency with the data     -> partial credit with specific feedback
       formula, 13C environments, 1H environments, MS molecular ion, required fragments
  4. passes everything but is not the key -> flagged for instructor review
"""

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


def grade(submission: str, key: AnswerKey) -> GradeResult:
    try:
        mol = chem.parse_structure(submission)
    except chem.StructureError as exc:
        return GradeResult(score=0.0, correct=False, feedback=[str(exc)])

    smiles = chem.canonical_smiles(mol)
    ikey = chem.inchikey(mol, key.stereo)
    accepted = {chem.inchikey(chem.parse_structure(s), key.stereo) for s in key.accepted}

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
    w = key.weights
    checks: list[Check] = []

    got = chem.normalise_formula(chem.formula(mol))
    want = chem.normalise_formula(key.formula)
    checks.append(
        Check(
            id="formula",
            label="Molecular formula",
            passed=got == want,
            weight=w.get("formula", 0),
            feedback=f"Your structure is {got}, but the formula given is {want}."
            if got != want
            else "",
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
        checks.append(
            Check(
                id="ms",
                label="Molecular ion",
                passed=ok,
                weight=w.get("ms", 0),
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
