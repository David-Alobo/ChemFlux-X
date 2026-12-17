"""Thin RDKit helpers used by grading and validation."""

import re
from collections import Counter

from rdkit import Chem, RDLogger
from rdkit.Chem import Descriptors, rdDepictor, rdMolDescriptors
from rdkit.Chem.Draw import rdMolDraw2D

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


def is_empty(text: str) -> bool:
    """Whether a submission holds no structure at all.

    This is the mis-click case: the editor was opened and Check was pressed without anything
    being drawn. It is deliberately narrower than "did not parse". A drawing with an
    impossible valence, or one in disconnected pieces, is a real answer that happens to be
    wrong, and is marked as such; an empty canvas is not an answer and there is nothing to
    mark. The MOL block is read without sanitising so that a chemically invalid drawing
    still counts its atoms rather than failing and looking empty.

    Args:
        text: The submission, as SMILES or a MOL block.

    Returns:
        True when there is nothing to grade. False whenever that is not certain, so a real
        answer is never thrown away by this check.
    """
    if not (text or "").strip():
        return True
    if "M  END" in text:
        mol = Chem.MolFromMolBlock(text, sanitize=False)
        return mol is not None and mol.GetNumAtoms() == 0
    return False


def canonical_smiles(mol: Chem.Mol) -> str:
    return Chem.MolToSmiles(mol)


def inchikey(mol: Chem.Mol, stereo: str = "ignore") -> str:
    if stereo == "ignore":
        mol = Chem.Mol(mol)
        Chem.RemoveStereochemistry(mol)
    return Chem.MolToInchiKey(mol)


def formula(mol: Chem.Mol) -> str:
    """The molecular formula in Hill order, charge included, as RDKit writes it.

    RDKit appends the net charge itself: acetate is "C2H3O2-", methylammonium "CH6N+".

    Args:
        mol: The molecule.

    Returns:
        A formula string, e.g. "C9H10O2".
    """
    return rdMolDescriptors.CalcMolFormula(mol)


def formal_charge(mol: Chem.Mol) -> int:
    """The net formal charge of a structure, summed over its atoms by RDKit.

    This is the authoritative charge for anything that has been parsed into a molecule; the
    string parsing below is only for a formula an author typed, where there is no molecule to
    ask. A charge-separated group reads as the chemistry intends: nitrobenzene's N+ and O-
    cancel to 0.

    Args:
        mol: The molecule.

    Returns:
        The signed net charge, 0 for a neutral molecule.
    """
    return Chem.GetFormalCharge(mol)


_CLEAN_RE = re.compile(r"[\s()\[\]]")
_ELEMENT_RE = re.compile(r"([A-Z][a-z]?)(\d*)")
# A trailing charge, taken off the end before any element is counted. RDKit always writes the
# sign first ("C2H3O2-", "CH6N+2"), which is unambiguous. The sign-last spelling an author
# might type is only accepted when a space separates it ("CH3NH3 1+"), because without one
# there is no telling "C2H3O2 2-" from a formula ending in O22 that carries a single minus.
_CHARGE_RE = re.compile(r"(?:([+-])(\d*)|\s(\d*)([+-]))\s*$")


def _split_formula(text: str) -> tuple[Counter, int]:
    """Split a formula string into its element counts and its net charge.

    The charge comes off the end first; only then are elements counted, each token taking its
    own digits with it. Doing it in that order is what keeps the two apart: in "C2H3O2-" the
    2 belongs to the oxygen, and in "CH3NH3 1+" the 1 belongs to the charge.

    Args:
        text: A formula such as "C9H10O2", "C2H3O2-" or "C6H5(NO2)".

    Returns:
        The element counts, and the signed net charge (0 if the string carries none).
    """
    body = (text or "").strip()
    charge = 0
    match = _CHARGE_RE.search(body)
    if match is not None:
        sign_first, digits_after, digits_before, sign_last = match.groups()
        sign = sign_first or sign_last
        charge = int(digits_after or digits_before or "1") * (1 if sign == "+" else -1)
        body = body[: match.start()]

    counts: Counter = Counter()
    clean = _CLEAN_RE.sub("", body)
    pos = 0
    while (element := _ELEMENT_RE.match(clean, pos)) is not None:
        symbol, digits = element.groups()
        counts[symbol] += int(digits) if digits else 1
        pos = element.end()
    return counts, charge


def parse_formula(text: str) -> Counter:
    """Count the elements in a formula string, ignoring spaces, brackets and any charge.

    Args:
        text: A formula such as "C9H10O2", "CH3CH2OH" or "C6H5(NO2)".

    Returns:
        Element symbol to count. An element not in the string is absent from the Counter
        rather than present with a count of zero, which is what lets normalise_formula tell
        "no hydrogens" from "one hydrogen".
    """
    return _split_formula(text)[0]


def parse_charge(text: str) -> int:
    """The net charge a formula string carries, 0 if it carries none or cannot be read.

    Use formal_charge for anything that has been parsed into a molecule. This is for an
    answer key's formula field, which is a string an author typed.

    Args:
        text: A formula, with or without a trailing charge.

    Returns:
        The signed charge: "C2H3O2-" gives -1, "CH6N+2" gives 2, "C9H10O2" gives 0.
    """
    return _split_formula(text)[1]


def _charge_suffix(charge: int) -> str:
    """Write a net charge the way RDKit does: "" for neutral, then "+", "-", "+2", "-3"."""
    if charge == 0:
        return ""
    sign = "+" if charge > 0 else "-"
    return sign if abs(charge) == 1 else f"{sign}{abs(charge)}"


def normalise_formula(text: str) -> str:
    """Hill-order a formula string so 'O2C9H10' == 'C9H10O2'.

    Carbon first, then hydrogen if there is any, then everything else alphabetically; with no
    carbon, everything alphabetically. An element with no atoms is left out, so CCl4 stays
    CCl4 instead of gaining a phantom hydrogen. A net charge is kept, in RDKit's spelling, so
    an ion does not compare equal to the neutral formula the question asked for.

    The output is exactly what formula() returns for the same composition, which is the point:
    an author's typed formula and RDKit's are compared as strings.

    Args:
        text: A formula in any order, e.g. "O2C9H10".

    Returns:
        The same formula in Hill order, e.g. "C9H10O2".
    """
    counts, charge = _split_formula(text)
    if "C" in counts:
        rest = sorted(el for el in counts if el not in ("C", "H"))
        order = ["C"] + (["H"] if counts["H"] else []) + rest
    else:
        order = sorted(counts)
    body = "".join(f"{el}{counts[el] if counts[el] > 1 else ''}" for el in order)
    return body + _charge_suffix(charge)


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


def depict(mol: Chem.Mol, width: int = 320, height: int = 220) -> str:
    """Draw a molecule as an SVG.

    Used by the review queue, where an instructor has to judge a structure a student drew:
    nobody reads CCC(=O)OC at a glance. Drawn on the server because RDKit is already here,
    and because the alternative is mounting Ketcher's WebAssembly bundle to show a picture.

    The SVG is generated by RDKit from the parsed molecule, so no part of the caller's
    input is echoed into the markup.

    Args:
        mol: The molecule to draw.
        width: Image width in pixels.
        height: Image height in pixels.

    Returns:
        A complete SVG document.
    """
    drawable = Chem.Mol(mol)
    # Coordinates come from the drawing code, not the input: a MOL block may carry its own,
    # and a SMILES carries none. Recomputing gives every depiction the same house style.
    rdDepictor.Compute2DCoords(drawable)
    drawer = rdMolDraw2D.MolDraw2DSVG(width, height)
    drawer.drawOptions().clearBackground = False
    rdMolDraw2D.PrepareAndDrawMolecule(drawer, drawable)
    drawer.FinishDrawing()
    return drawer.GetDrawingText()
