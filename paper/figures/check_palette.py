"""Check that the figure palette survives colour-blind vision.

Simulates the three dichromacies with the Machado et al. (2009) severity-1.0
matrices, then measures every pair of colours as a CIE-independent distance in
OKLab (scaled by 100, the convention used for perceptual palette checks).

Thresholds:
    normal vision   >= 15   below this, full-colour readers cannot separate the pair
    each dichromacy >=  8   below this, the pair needs a second, non-colour cue

Run:
    python check_palette.py            # checks the figure palette, writes the report
"""

from __future__ import annotations

import pathlib

import numpy as np

# Chosen by search over the Okabe & Ito (2008) and Paul Tol qualitative sets,
# maximising the smallest pairwise separation across normal vision and all three
# dichromacies, subject to every colour reaching WCAG 3:1 against a white page.
# Four hues plus ink could not clear the floors at printable contrast (best 0.95
# of floor), so the figure uses three and distinguishes the instructor path by a
# dashed stroke instead of a fourth colour.
PALETTE: dict[str, str] = {
    "platform": "#009E73",     # green      - ChemFlux-X itself
    "grading": "#D55E00",      # vermillion - the chemistry grading path
    "vle": "#AA4499",          # purple     - the learning environment
    "ink": "#333333",          # neutral    - flows, rules, body text
}

# Machado, Oliveira & Fernandes (2009), IEEE TVCG 15(6):1291-1298, severity 1.0.
DICHROMACY: dict[str, np.ndarray] = {
    "protanopia": np.array([
        [0.152286, 1.052583, -0.204868],
        [0.114503, 0.786281, 0.099216],
        [-0.003882, -0.048116, 1.051998],
    ]),
    "deuteranopia": np.array([
        [0.367322, 0.860646, -0.227968],
        [0.280085, 0.672501, 0.047413],
        [-0.011820, 0.042940, 0.968881],
    ]),
    "tritanopia": np.array([
        [1.255528, -0.076749, -0.178779],
        [-0.078411, 0.930809, 0.147602],
        [0.004733, 0.691367, 0.303900],
    ]),
}


def _hex_to_rgb(value: str) -> np.ndarray:
    """Convert '#rrggbb' to an sRGB array in [0, 1]."""
    value = value.lstrip("#")
    return np.array([int(value[i:i + 2], 16) for i in (0, 2, 4)]) / 255.0


def _to_linear(srgb: np.ndarray) -> np.ndarray:
    """Undo the sRGB transfer function."""
    return np.where(srgb <= 0.04045, srgb / 12.92, ((srgb + 0.055) / 1.055) ** 2.4)


def _to_srgb(linear: np.ndarray) -> np.ndarray:
    """Apply the sRGB transfer function and clip to gamut."""
    out = np.where(linear <= 0.0031308, linear * 12.92,
                   1.055 * np.clip(linear, 0, None) ** (1 / 2.4) - 0.055)
    return np.clip(out, 0.0, 1.0)


def simulate(srgb: np.ndarray, kind: str) -> np.ndarray:
    """Return the colour as seen with the named dichromacy."""
    return _to_srgb(DICHROMACY[kind] @ _to_linear(srgb))


def to_oklab(srgb: np.ndarray) -> np.ndarray:
    """Convert sRGB to OKLab (Bjorn Ottosson, 2020)."""
    linear = _to_linear(srgb)
    m1 = np.array([
        [0.4122214708, 0.5363325363, 0.0514459929],
        [0.2119034982, 0.6806995451, 0.1073969566],
        [0.0883024619, 0.2817188376, 0.6299787005],
    ])
    m2 = np.array([
        [0.2104542553, 0.7936177850, -0.0040720468],
        [1.9779984951, -2.4285922050, 0.4505937099],
        [0.0259040371, 0.7827717662, -0.8086757660],
    ])
    return m2 @ np.cbrt(m1 @ linear)


def distance(a: np.ndarray, b: np.ndarray) -> float:
    """Perceptual distance between two sRGB colours, OKLab scaled by 100."""
    return float(np.linalg.norm(to_oklab(a) - to_oklab(b)) * 100)


def report() -> tuple[str, bool]:
    """Build the report text and say whether every pair passed."""
    names = list(PALETTE)
    rgb = {n: _hex_to_rgb(h) for n, h in PALETTE.items()}
    views = ["normal", *DICHROMACY]
    floor = {"normal": 15.0, "protanopia": 8.0, "deuteranopia": 8.0, "tritanopia": 8.0}

    lines = [
        "ChemFlux-X figure palette check",
        "Colours from the Okabe & Ito (2008) and Paul Tol qualitative sets.",
        "Distances are OKLab x100; dichromacy simulated with Machado et al. (2009), severity 1.0.",
        f"Floors: normal >= {floor['normal']:.0f}, each dichromacy >= 8",
        "",
        f"{'pair':<22}" + "".join(f"{v:>14}" for v in views) + "   verdict",
        "-" * (22 + 14 * len(views) + 11),
    ]
    ok = True
    for i, a in enumerate(names):
        for b in names[i + 1:]:
            row, worst_ok = [], True
            for view in views:
                ca = rgb[a] if view == "normal" else simulate(rgb[a], view)
                cb = rgb[b] if view == "normal" else simulate(rgb[b], view)
                d = distance(ca, cb)
                passed = d >= floor[view]
                worst_ok &= passed
                row.append(f"{d:>10.1f} {'ok ' if passed else 'FAIL'}")
            ok &= worst_ok
            lines.append(f"{a + ' / ' + b:<22}" + "".join(row) +
                         ("   pass" if worst_ok else "   FAIL"))
    lines += ["", "ALL PAIRS PASS" if ok else "SOME PAIRS FAIL - re-pick those colours"]
    return "\n".join(lines), ok


if __name__ == "__main__":
    text, passed = report()
    print(text)
    out = pathlib.Path(__file__).with_name("palette-check.txt")
    out.write_text(text + "\n", encoding="utf-8")
    print(f"\nwritten: {out}")
    raise SystemExit(0 if passed else 1)
