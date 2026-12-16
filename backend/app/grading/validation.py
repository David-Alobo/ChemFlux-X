"""Publish-time checks on an answer key, so a broken question never reaches students."""

from pydantic import BaseModel

from app.grading import chem
from app.grading.answer_key import AnswerKey


class ValidationReport(BaseModel):
    ok: bool
    errors: list[str] = []
    warnings: list[str] = []
    computed: dict = {}


def validate_answer_key(key: AnswerKey) -> ValidationReport:
    errors: list[str] = []
    warnings: list[str] = []
    computed: dict = {"dbe": chem.degree_of_unsaturation(key.formula), "accepted": []}

    want = chem.normalise_formula(key.formula)
    keys_seen: set[str] = set()

    for smi in key.accepted:
        try:
            mol = chem.parse_structure(smi)
        except chem.StructureError as exc:
            errors.append(f"Accepted answer {smi!r}: {exc}")
            continue

        ikey = chem.inchikey(mol, key.stereo)
        if ikey in keys_seen:
            warnings.append(f"Accepted answer {smi!r} duplicates another accepted answer.")
        keys_seen.add(ikey)

        info = {
            "smiles": chem.canonical_smiles(mol),
            "formula": chem.formula(mol),
            "c13_environments": chem.count_carbon_environments(mol),
            "h1_environments": chem.count_proton_environments(mol),
            "monoisotopic_mass": round(chem.monoisotopic_mass(mol), 4),
        }
        computed["accepted"].append(info)

        if chem.normalise_formula(info["formula"]) != want:
            errors.append(f"Accepted answer {smi!r} is {info['formula']}, not {want}.")

        obs = key.observed
        # Observed counts may legitimately be lower (accidental overlap), never higher.
        if obs.c13_signals is not None and obs.c13_signals > info["c13_environments"]:
            errors.append(
                f"13C: {obs.c13_signals} signals observed but {smi!r} has only "
                f"{info['c13_environments']} carbon environments."
            )
        elif obs.c13_signals is not None and obs.c13_signals < info["c13_environments"]:
            warnings.append(
                f"13C: {obs.c13_signals} signals observed vs {info['c13_environments']} "
                f"environments in {smi!r}. Fine if signals overlap, but students drawing the "
                "right answer will fail the 13C check."
            )
        if obs.h1_signals is not None and obs.h1_signals != info["h1_environments"]:
            warnings.append(
                f"1H: {obs.h1_signals} signals observed vs {info['h1_environments']} "
                f"topological environments in {smi!r}."
            )
        if obs.ms_mz is not None and abs(info["monoisotopic_mass"] - obs.ms_mz) > obs.ms_tolerance:
            errors.append(
                f"MS: m/z {obs.ms_mz:g} does not match the mass of {smi!r} "
                f"({info['monoisotopic_mass']:.4f})."
            )

        for frag in key.required_fragments:
            try:
                if not chem.has_fragment(mol, frag.smarts):
                    errors.append(f"Required fragment '{frag.label}' is absent from {smi!r}.")
            except chem.StructureError as exc:
                errors.append(str(exc))

    return ValidationReport(ok=not errors, errors=errors, warnings=warnings, computed=computed)
