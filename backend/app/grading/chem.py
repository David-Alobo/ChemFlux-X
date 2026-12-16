"""Thin RDKit helpers used by grading and validation."""

import re
from collections import Counter

from rdkit import Chem, RDLogger
from rdkit.Chem import Descriptors, rdMolDescriptors

RDLogger.DisableLog("rdApp.*")  # parse errors are reported to the user, not the log


class StructureError(ValueError):
    pass


def parse_structure(text: str) -> Chem.Mol:
    """Parse SMILES or a MOL block (Ketcher can export either). Raises StructureError."""
    text = text or ""
    if not text.strip():
        raise StructureError("No structure was submitted.")
    if "M  END" in text:
        # Don't strip a MOL block: its first (name) line may be blank and is significant.
        mol = Chem.MolFromMolBlock(text)
    else:
        mol = Chem.MolFromSmiles(text.strip())
    if mol is None:
        raise StructureError("The structure could not be read. Check valences and charges.")
    if mol.GetNumAtoms() == 0:
        raise StructureError("The structure is empty.")
    if len(Chem.GetMolFrags(mol)) > 1:
        raise StructureError("Submit a single molecule (the drawing has disconnected pieces).")
    return mol


def canonical_smiles(mol: Chem.Mol) -> str:
    return Chem.MolToSmiles(mol)


def inchikey(mol: Chem.Mol, stereo: str = "ignore") -> str:
    if stereo == "ignore":
        mol = Chem.Mol(mol)
        Chem.RemoveStereochemistry(mol)
    return Chem.MolToInchiKey(mol)


def formula(mol: Chem.Mol) -> str:
    return rdMolDescriptors.CalcMolFormula(mol)


_FORMULA_RE = re.compile(r"([A-Z][a-z]?)(\d*)")


def parse_formula(text: str) -> Counter:
    counts: Counter = Counter()
    for el, n in _FORMULA_RE.findall(text.replace(" ", "")):
        counts[el] += int(n) if n else 1
    return counts


def normalise_formula(text: str) -> str:
    """Hill-order a formula string so 'O2C9H10' == 'C9H10O2'."""
    c = parse_formula(text)
    order = (["C", "H"] if "C" in c else []) + sorted(
        k for k in c if k not in ("C", "H") or "C" not in c
    )
    return "".join(f"{el}{c[el] if c[el] > 1 else ''}" for el in order)


def degree_of_unsaturation(formula_text: str) -> float:
    """DBE = C - H/2 - X/2 + N/2 + 1 (O and S do not contribute)."""
    c = parse_formula(formula_text)
    halogens = sum(c[x] for x in ("F", "Cl", "Br", "I"))
    return c["C"] - c["H"] / 2 - halogens / 2 + (c["N"] + c["P"]) / 2 + 1


def _symmetry_classes(mol: Chem.Mol, element: str) -> int:
    ranks = list(Chem.CanonicalRankAtoms(mol, breakTies=False))
    return len({ranks[a.GetIdx()] for a in mol.GetAtoms() if a.GetSymbol() == element})


def count_carbon_environments(mol: Chem.Mol) -> int:
    """Topologically distinct carbons: the expected number of 13C signals.

    Caveat: topological symmetry only. Accidental overlap in real spectra can give fewer
    signals, so observed counts in answer keys should be what the spectrum actually shows.
    """
    return _symmetry_classes(mol, "C")


def count_proton_environments(mol: Chem.Mol) -> int:
    """Topologically distinct hydrogens (diastereotopic protons are not distinguished)."""
    return _symmetry_classes(Chem.AddHs(mol), "H")


def monoisotopic_mass(mol: Chem.Mol) -> float:
    return Descriptors.ExactMolWt(mol)


def has_fragment(mol: Chem.Mol, smarts: str) -> bool:
    patt = Chem.MolFromSmarts(smarts)
    if patt is None:
        raise StructureError(f"Invalid SMARTS in answer key: {smarts}")
    return mol.HasSubstructMatch(patt)
