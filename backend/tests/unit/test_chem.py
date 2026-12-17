"""Unit tests for the RDKit helpers in app.grading.chem."""

import pytest
from rdkit import Chem

from app.grading import chem

ANSWER = "COc1ccc(C(C)=O)cc1"  # 4-methoxyacetophenone


# --- parse_structure -----------------------------------------------------------------------


class TestParseStructure:
    def test_smiles(self):
        mol = chem.parse_structure(ANSWER)
        assert mol.GetNumAtoms() == 11

    def test_smiles_with_surrounding_whitespace(self):
        assert chem.parse_structure(f"  {ANSWER}\n").GetNumAtoms() == 11

    def test_molblock(self):
        block = Chem.MolToMolBlock(Chem.MolFromSmiles(ANSWER))
        assert chem.canonical_smiles(chem.parse_structure(block)) == chem.canonical_smiles(
            Chem.MolFromSmiles(ANSWER)
        )

    def test_molblock_with_blank_name_line_is_not_stripped(self):
        block = Chem.MolToMolBlock(Chem.MolFromSmiles("CCO"))
        assert block.startswith("\n")  # RDKit writes an empty name line
        assert chem.parse_structure(block).GetNumAtoms() == 3

    @pytest.mark.parametrize("empty", ["", "   ", "\n", None])
    def test_empty_input(self, empty):
        with pytest.raises(chem.StructureError, match="No structure"):
            chem.parse_structure(empty)

    @pytest.mark.parametrize("bad", ["C1CC", "xyz", "C(C)(C)(C)(C)C", "c1cccc1"])
    def test_unreadable(self, bad):
        with pytest.raises(chem.StructureError, match="could not be read"):
            chem.parse_structure(bad)

    def test_disconnected(self):
        with pytest.raises(chem.StructureError, match="single molecule"):
            chem.parse_structure("CCO.O")


# --- identity ------------------------------------------------------------------------------


class TestIdentity:
    @pytest.mark.parametrize("variant", ["CC(=O)c1ccc(OC)cc1", "O=C(C)c1ccc(cc1)OC"])
    def test_canonical_smiles_is_representation_independent(self, variant):
        a = chem.canonical_smiles(chem.parse_structure(ANSWER))
        b = chem.canonical_smiles(chem.parse_structure(variant))
        assert a == b

    def test_inchikey_ignore_stereo_merges_enantiomers(self):
        r = chem.parse_structure("C[C@H](O)CC")
        s = chem.parse_structure("C[C@@H](O)CC")
        assert chem.inchikey(r, "ignore") == chem.inchikey(s, "ignore")
        assert chem.inchikey(r, "strict") != chem.inchikey(s, "strict")

    def test_inchikey_ignore_stereo_does_not_mutate_input(self):
        mol = chem.parse_structure("C[C@H](O)CC")
        chem.inchikey(mol, "ignore")
        assert "@" in Chem.MolToSmiles(mol)

    def test_inchikey_ignore_stereo_merges_cis_trans(self):
        cis = chem.parse_structure("C/C=C\\C")
        trans = chem.parse_structure("C/C=C/C")
        assert chem.inchikey(cis, "ignore") == chem.inchikey(trans, "ignore")
        assert chem.inchikey(cis, "strict") != chem.inchikey(trans, "strict")

    def test_constitutional_isomers_differ(self):
        para = chem.parse_structure(ANSWER)
        meta = chem.parse_structure("COc1cccc(C(C)=O)c1")
        assert chem.inchikey(para) != chem.inchikey(meta)


# --- formulae ------------------------------------------------------------------------------


class TestFormula:
    @pytest.mark.parametrize(
        ("smiles", "formula"),
        [(ANSWER, "C9H10O2"), ("CCO", "C2H6O"), ("c1ccncc1", "C5H5N"), ("CCBr", "C2H5Br")],
    )
    def test_formula(self, smiles, formula):
        assert chem.formula(chem.parse_structure(smiles)) == formula

    @pytest.mark.parametrize(
        ("raw", "normalised"),
        [
            ("C9H10O2", "C9H10O2"),
            ("O2C9H10", "C9H10O2"),
            ("H10 C9 O2", "C9H10O2"),
            ("CH4", "CH4"),
            ("C2H5Br", "C2H5Br"),
            ("BrH5C2", "C2H5Br"),
            ("C5H5N", "C5H5N"),
            ("H2O", "H2O"),  # no carbon: plain alphabetical
            ("OH2", "H2O"),
            ("NaCl", "ClNa"),
        ],
    )
    def test_normalise_formula(self, raw, normalised):
        assert chem.normalise_formula(raw) == normalised

    def test_parse_formula_sums_repeated_elements(self):
        assert chem.parse_formula("CH3CH2OH") == {"C": 2, "H": 6, "O": 1}

    @pytest.mark.parametrize(
        ("formula", "dbe"),
        [
            ("C9H10O2", 5),  # ring + 3 C=C + C=O
            ("C6H6", 4),
            ("C6H12", 1),
            ("C2H6O", 0),
            ("C5H5N", 4),  # N adds half
            ("C2H5Br", 0),  # halogen counts like H
            ("CH2Cl2", 0),
            ("C2H3N", 2),  # acetonitrile
        ],
    )
    def test_degree_of_unsaturation(self, formula, dbe):
        assert chem.degree_of_unsaturation(formula) == dbe


class TestFormulaWithoutHydrogen:
    """Carbon-bearing formulae that have no hydrogen at all.

    Hill order puts hydrogen second, but only when the molecule has any. Every carbon
    compound in the parametrisation above has hydrogen, which is how normalise_formula
    turned CCl4 into "CHCl4", with a hydrogen the molecule does not contain.
    """

    @pytest.mark.parametrize(
        ("raw", "normalised"),
        [
            ("CCl4", "CCl4"),
            ("Cl4C", "CCl4"),
            ("CO2", "CO2"),
            ("O2C", "CO2"),
            ("C6Cl6", "C6Cl6"),
            ("CS2", "CS2"),
            ("CCl2F2", "CCl2F2"),
        ],
    )
    def test_no_phantom_hydrogen(self, raw, normalised):
        assert chem.normalise_formula(raw) == normalised

    @pytest.mark.parametrize("smiles", ["ClC(Cl)(Cl)Cl", "O=C=O", "S=C=S", "FC(F)(Cl)Cl"])
    def test_rdkits_own_output_is_already_normalised(self, smiles):
        written = chem.formula(chem.parse_structure(smiles))
        assert chem.normalise_formula(written) == written


class TestCharge:
    """Charge comes from RDKit for a structure, and off the end of the string for a key."""

    @pytest.mark.parametrize(
        ("smiles", "charge"),
        [
            ("CC(=O)[O-]", -1),
            ("C[NH3+]", 1),
            ("[O-]C(=O)CC(=O)[O-]", -2),
            ("COc1ccc(C(C)=O)cc1", 0),
            ("c1ccccc1[N+](=O)[O-]", 0),  # charge-separated nitro: the two cancel
        ],
    )
    def test_formal_charge(self, smiles, charge):
        assert chem.formal_charge(chem.parse_structure(smiles)) == charge

    @pytest.mark.parametrize(
        ("raw", "charge"),
        [
            ("C9H10O2", 0),
            ("C2H3O2-", -1),  # the 2 belongs to the oxygen, not to the charge
            ("C9H10NO2+", 1),
            ("CH6N+2", 2),
            ("C3H2O4-2", -2),
            ("Ca+2", 2),
            ("CH3NH3 1+", 1),  # sign last, which we read only when a space separates it
            ("C2H3O2 2-", -2),
        ],
    )
    def test_parse_charge(self, raw, charge):
        assert chem.parse_charge(raw) == charge

    @pytest.mark.parametrize(
        ("raw", "counts"),
        [
            ("C2H3O2-", {"C": 2, "H": 3, "O": 2}),
            ("C9H10NO2+", {"C": 9, "H": 10, "N": 1, "O": 2}),
            ("CH3NH3 1+", {"C": 1, "H": 6, "N": 1}),
        ],
    )
    def test_the_charge_does_not_disturb_the_element_counts(self, raw, counts):
        assert chem.parse_formula(raw) == counts

    @pytest.mark.parametrize("smiles", ["CC(=O)[O-]", "C[NH3+]", "[O-]C(=O)CC(=O)[O-]"])
    def test_an_ion_round_trips(self, smiles):
        written = chem.formula(chem.parse_structure(smiles))
        assert chem.normalise_formula(written) == written

    def test_an_ion_is_not_the_neutral_formula(self):
        assert chem.normalise_formula("C2H3O2-") != chem.normalise_formula("C2H3O2")


# --- environments, mass, fragments ---------------------------------------------------------


class TestEnvironments:
    @pytest.mark.parametrize(
        ("smiles", "n_c", "n_h"),
        [
            (ANSWER, 7, 4),
            ("COc1cccc(C(C)=O)c1", 9, 6),  # meta: no symmetry
            ("CC(=O)OCC", 4, 3),  # ethyl acetate
            ("c1ccccc1", 1, 1),
            ("Cc1ccccc1", 5, 4),  # toluene: Me, ipso, o, m, p
            ("Cc1ccc(C)cc1", 3, 2),  # p-xylene
            ("CC(C)(C)O", 2, 2),
            ("C1CCCCC1", 1, 1),
            ("CC(C)=O", 2, 1),  # acetone
            ("OCCO", 1, 2),
        ],
    )
    def test_counts(self, smiles, n_c, n_h):
        mol = chem.parse_structure(smiles)
        assert chem.count_carbon_environments(mol) == n_c
        assert chem.count_proton_environments(mol) == n_h

    def test_no_carbon(self):
        assert chem.count_carbon_environments(chem.parse_structure("O")) == 0

    def test_counts_do_not_add_hydrogens_to_input(self):
        mol = chem.parse_structure("CCO")
        chem.count_proton_environments(mol)
        assert mol.GetNumAtoms() == 3


class TestMassAndFragments:
    @pytest.mark.parametrize(
        ("smiles", "mass"),
        [(ANSWER, 150.0681), ("CCO", 46.0419), ("CCBr", 107.9575)],  # 79Br
    )
    def test_monoisotopic_mass(self, smiles, mass):
        assert chem.monoisotopic_mass(chem.parse_structure(smiles)) == pytest.approx(mass, abs=1e-3)

    @pytest.mark.parametrize(
        ("smiles", "smarts", "expected"),
        [
            (ANSWER, "[#6][CX3](=O)[#6]", True),  # ketone
            ("COC(=O)c1ccccc1", "[#6][CX3](=O)[#6]", False),  # ester is not a ketone
            (ANSWER, "c[OX2][CH3]", True),
            ("COC(=O)c1ccccc1", "c[OX2][CH3]", False),
            (ANSWER, "[c;H0]1[cH][cH][c;H0][cH][cH]1", True),  # para
            ("COc1cccc(C(C)=O)c1", "[c;H0]1[cH][cH][c;H0][cH][cH]1", False),
        ],
    )
    def test_has_fragment(self, smiles, smarts, expected):
        assert chem.has_fragment(chem.parse_structure(smiles), smarts) is expected

    def test_invalid_smarts(self):
        with pytest.raises(chem.StructureError, match="Invalid SMARTS"):
            chem.has_fragment(chem.parse_structure("CCO"), "[C")


class TestIsEmpty:
    """What counts as nothing to mark.

    This decides whether a submission is refused outright or graded, so the line between
    "nothing was drawn" and "something wrong was drawn" has to sit exactly where it is: a
    wrong drawing is an answer and must still be marked.
    """

    # An empty canvas, as Ketcher exports it.
    EMPTY_CANVAS = "\n  Ketcher 12172026152\n\n  0  0  0     0  0            999 V2000\nM  END\n"

    @pytest.mark.parametrize("empty", ["", "   ", "\n", None, EMPTY_CANVAS])
    def test_nothing_drawn(self, empty):
        assert chem.is_empty(empty) is True

    def test_a_drawn_molecule(self):
        assert chem.is_empty(Chem.MolToMolBlock(Chem.MolFromSmiles("CCO"))) is False

    @pytest.mark.parametrize("drawn", ["CCO", "C1CC", "xyz", "C(C)(C)(C)(C)C", "CCO.O"])
    def test_anything_a_student_typed_or_drew_is_not_empty(self, drawn):
        # Unreadable and disconnected submissions are wrong answers, not absent ones. They
        # go on to be graded and recorded; only a blank canvas is refused.
        assert chem.is_empty(drawn) is False

    def test_an_impossible_valence_still_counts_its_atoms(self):
        # Sanitisation would fail on this; the atom count must still be read, or a bad
        # drawing would look like an empty one and escape marking.
        block = Chem.MolToMolBlock(Chem.MolFromSmiles("C(C)(C)(C)C"))
        block = block.replace("M  END", "M  CHG  1   1   3\nM  END")
        assert chem.is_empty(block) is False
