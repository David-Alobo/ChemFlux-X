"""Very simple 1D NMR spectrum simulation + JCAMP-DX writer.

Good enough for demo/practice data: first-order multiplets as Lorentzian lines, no strong
coupling, no second-order effects. Anything produced here must be stored with
is_simulated=True so students can tell it apart from real instrument data.
"""

import math
import random
from datetime import UTC, datetime

# Pascal's triangle intensities for first-order n+1 multiplets.
_MULTIPLICITY = {"s": 0, "d": 1, "t": 2, "q": 3, "quint": 4, "sext": 5, "sept": 6}


def _lorentzian(x: float, x0: float, half_width: float) -> float:
    return half_width**2 / ((x - x0) ** 2 + half_width**2)


def _lines_1h(peaks, freq_mhz):
    """Expand (ppm, nH, mult, J) peaks into (Hz, intensity) lines."""
    lines = []
    for ppm, n_h, mult, j in peaks:
        k = _MULTIPLICITY[mult]
        coeffs = [math.comb(k, i) for i in range(k + 1)]
        total = sum(coeffs)
        centre = ppm * freq_mhz
        for i, c in enumerate(coeffs):
            offset = (i - k / 2) * j
            lines.append((centre + offset, n_h * c / total))
    return lines


def simulate_1h(
    peaks,
    freq_mhz=400.0,
    ppm_range=(11.0, -1.0),
    npoints=16384,
    linewidth_hz=1.0,
    noise=0.002,
    seed=0,
):
    lines = _lines_1h(peaks, freq_mhz)
    return _render(lines, freq_mhz, ppm_range, npoints, linewidth_hz, noise, seed)


def simulate_13c(
    peaks,
    freq_mhz=100.6,
    ppm_range=(220.0, -10.0),
    npoints=32768,
    linewidth_hz=2.0,
    noise=0.01,
    seed=1,
):
    lines = [(ppm * freq_mhz, intensity) for ppm, intensity in peaks]
    return _render(lines, freq_mhz, ppm_range, npoints, linewidth_hz, noise, seed)


def _render(lines, freq_mhz, ppm_range, npoints, linewidth_hz, noise, seed):
    rng = random.Random(seed)
    first_hz, last_hz = ppm_range[0] * freq_mhz, ppm_range[1] * freq_mhz
    step = (last_hz - first_hz) / (npoints - 1)
    hw = linewidth_hz / 2
    xs = [first_hz + i * step for i in range(npoints)]
    ys = []
    for x in xs:
        y = 0.0
        for x0, inten in lines:
            if abs(x - x0) < 400 * hw:  # skip far-away lines (cheap speed-up)
                y += inten * _lorentzian(x, x0, hw)
        ys.append(y + rng.gauss(0, noise))
    return xs, ys


def to_jcamp(xs, ys, *, title, nucleus, freq_mhz, solvent="CDCl3", origin="ChemFlux-X"):
    """Serialise a 1D NMR spectrum as JCAMP-DX 5.01 (AFFN, X++(Y..Y), x in Hz)."""
    npoints = len(xs)
    ymax = max(abs(y) for y in ys) or 1.0
    yfactor = ymax / 1_000_000  # integer Y values up to ~1e6
    yint = [round(y / yfactor) for y in ys]
    xfactor = 1.0
    delta = (xs[-1] - xs[0]) / (npoints - 1)

    header = [
        f"##TITLE={title}",
        "##JCAMP-DX=5.01",
        "##DATA TYPE=NMR SPECTRUM",
        "##DATA CLASS=XYDATA",
        f"##ORIGIN={origin}",
        "##OWNER=public domain (simulated)",
        f"##LONGDATE={datetime.now(UTC):%Y/%m/%d %H:%M:%S}",
        "##$SIMULATED=TRUE",
        f"##.OBSERVE FREQUENCY={freq_mhz}",
        f"##.OBSERVE NUCLEUS=^{nucleus}",
        f"##.SOLVENT NAME={solvent}",
        "##XUNITS=HZ",
        "##YUNITS=ARBITRARY UNITS",
        f"##XFACTOR={xfactor}",
        f"##YFACTOR={yfactor:.10g}",
        f"##FIRSTX={xs[0]:.6f}",
        f"##LASTX={xs[-1]:.6f}",
        f"##DELTAX={delta:.10g}",
        f"##MAXY={max(yint)}",
        f"##MINY={min(yint)}",
        f"##NPOINTS={npoints}",
        f"##FIRSTY={yint[0]}",
        "##XYDATA=(X++(Y..Y))",
    ]
    body = []
    per_line = 10
    for i in range(0, npoints, per_line):
        x = xs[0] + i * delta
        body.append(f"{x / xfactor:.6f} " + " ".join(str(v) for v in yint[i : i + per_line]))
    return "\n".join(header + body + ["##END="]) + "\n"
