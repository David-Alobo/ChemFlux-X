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
