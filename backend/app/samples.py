"""Built-in sample problem used by the seed script and the tests.

4-Methoxyacetophenone, C9H10O2. The spectra shipped with it are SIMULATED from approximate
literature shifts (CDCl3) and are labelled as such; replace them with real instrument data.
"""

from app.grading import AnswerKey, Fragment, ObservedData

SAMPLE_TITLE = "Unknown A: C9H10O2"

SAMPLE_PROMPT = """\
An unknown compound has the molecular formula **C9H10O2**.
Its IR spectrum shows a strong band near 1675 cm⁻¹ and its EI mass spectrum a molecular ion
at m/z 150. Use the ¹H and ¹³C NMR spectra to propose a structure, then draw it.
"""

SAMPLE_PAYLOAD = {
    "formula": "C9H10O2",
    "given_data": {"ir": "strong band near 1675 cm-1", "ms": "M+ at m/z 150"},
}

SAMPLE_ANSWER_KEY = AnswerKey(
    accepted=["COc1ccc(C(C)=O)cc1"],
    formula="C9H10O2",
    observed=ObservedData(c13_signals=7, h1_signals=4, ms_mz=150),
    required_fragments=[
        Fragment(
            smarts="[#6][CX3](=O)[#6]",
            label="Ketone carbonyl",
            feedback="Look again at the IR band near 1675 cm⁻¹ and the 13C signal near 197 ppm: "
            "which carbonyl type fits a carbon flanked by two carbons?",
        ),
        Fragment(
            smarts="[c;H0]1[cH][cH][c;H0][cH][cH]1",
            label="Para-disubstituted benzene ring",
            feedback="The aromatic region shows two 2H doublets. What substitution pattern "
            "gives that?",
        ),
        Fragment(
            smarts="c[OX2][CH3]",
            label="Methoxy group on the ring",
            feedback="A 3H singlet near 3.9 ppm and a carbon near 55 ppm: where is that "
            "methyl attached?",
        ),
    ],
)

# Approximate shifts used to simulate the sample spectra.
# 1H: (shift ppm, n protons, multiplicity, J Hz)
SAMPLE_H1_PEAKS = [
    (7.94, 2, "d", 8.9),
    (6.93, 2, "d", 8.9),
    (3.87, 3, "s", 0.0),
    (2.56, 3, "s", 0.0),
]
# 13C (proton-decoupled): (shift ppm, relative intensity)
SAMPLE_C13_PEAKS = [
    (196.8, 0.35),
    (163.5, 0.35),
    (130.6, 1.0),
    (130.3, 0.35),
    (113.7, 1.0),
    (55.5, 0.8),
    (26.3, 0.8),
]
