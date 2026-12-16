"""Unit tests for the 1D NMR simulator and JCAMP-DX writer."""

import pytest

from app.samples import SAMPLE_C13_PEAKS, SAMPLE_H1_PEAKS
from app.spectra.simulate import _lines_1h, simulate_1h, simulate_13c, to_jcamp


def _read_jcamp(text: str):
    """Minimal reader for the X++(Y..Y) files we write: returns (header dict, xs, ys)."""
    header, xs, ys = {}, [], []
    in_data = False
    for line in text.splitlines():
        if line.startswith("##"):
            key, _, value = line[2:].partition("=")
            header[key] = value
            in_data = key == "XYDATA"
            continue
        if in_data and line.strip():
            parts = line.split()
            ys.extend(int(v) * float(header["YFACTOR"]) for v in parts[1:])
    first, delta = float(header["FIRSTX"]), float(header["DELTAX"])
    xs = [first + i * delta for i in range(len(ys))]
    return header, xs, ys


def _ppm_of_max(xs_hz, ys, freq):
    i = max(range(len(ys)), key=ys.__getitem__)
    return xs_hz[i] / freq


# --- multiplets ----------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("mult", "ratios"),
    [("s", [1]), ("d", [1, 1]), ("t", [1, 2, 1]), ("q", [1, 3, 3, 1]), ("quint", [1, 4, 6, 4, 1])],
)
def test_first_order_multiplet_intensities(mult, ratios):
    lines = _lines_1h([(2.0, 1, mult, 7.0)], freq_mhz=400)
    intensities = [i for _, i in lines]
    total = sum(ratios)
    assert intensities == pytest.approx([r / total for r in ratios])


def test_multiplet_lines_are_centred_and_spaced_by_j():
    lines = _lines_1h([(2.0, 3, "t", 7.0)], freq_mhz=400)
    positions = [x for x, _ in lines]
    assert positions == pytest.approx([800 - 7, 800, 800 + 7])


def test_multiplet_total_intensity_equals_proton_count():
    lines = _lines_1h([(1.2, 3, "t", 7.0), (4.1, 2, "q", 7.0)], freq_mhz=400)
    assert sum(i for _, i in lines) == pytest.approx(5)


# --- simulated spectra ---------------------------------------------------------------------


def test_simulate_1h_shape_and_range():
    xs, ys = simulate_1h(SAMPLE_H1_PEAKS, freq_mhz=400, npoints=4096)
    assert len(xs) == len(ys) == 4096
    assert xs[0] == pytest.approx(11 * 400) and xs[-1] == pytest.approx(-1 * 400)


def test_simulate_1h_tallest_peak_is_a_methyl_singlet():
    xs, ys = simulate_1h(SAMPLE_H1_PEAKS, freq_mhz=400, noise=0)
    assert _ppm_of_max(xs, ys, 400) == pytest.approx(3.87, abs=0.01)


def test_simulate_13c_peak_positions():
    xs, ys = simulate_13c([(77.0, 1.0)], freq_mhz=100.6, noise=0)
    assert _ppm_of_max(xs, ys, 100.6) == pytest.approx(77.0, abs=0.02)


def test_simulation_is_deterministic_for_a_seed():
    a = simulate_13c(SAMPLE_C13_PEAKS, npoints=2048, seed=3)
    b = simulate_13c(SAMPLE_C13_PEAKS, npoints=2048, seed=3)
    c = simulate_13c(SAMPLE_C13_PEAKS, npoints=2048, seed=4)
    assert a == b and a != c


# --- JCAMP-DX ------------------------------------------------------------------------------


@pytest.fixture(scope="module")
def h1_jcamp():
    xs, ys = simulate_1h(SAMPLE_H1_PEAKS, freq_mhz=400, npoints=4096, noise=0)
    return to_jcamp(xs, ys, title="test 1H", nucleus="1H", freq_mhz=400.0)


def test_jcamp_required_header_fields(h1_jcamp):
    header, _, _ = _read_jcamp(h1_jcamp)
    assert header["JCAMP-DX"] == "5.01"
    assert header["DATA TYPE"] == "NMR SPECTRUM"
    assert header[".OBSERVE NUCLEUS"] == "^1H"
    assert header[".OBSERVE FREQUENCY"] == "400.0"
    assert header["XUNITS"] == "HZ"
    assert header["NPOINTS"] == "4096"
    assert header["$SIMULATED"] == "TRUE"
    assert h1_jcamp.rstrip().endswith("##END=")


def test_jcamp_round_trip_preserves_data(h1_jcamp):
    header, xs, ys = _read_jcamp(h1_jcamp)
    assert len(ys) == int(header["NPOINTS"])
    assert xs[0] == pytest.approx(float(header["FIRSTX"]))
    assert xs[-1] == pytest.approx(float(header["LASTX"]), abs=1e-3)
    assert _ppm_of_max(xs, ys, 400) == pytest.approx(3.87, abs=0.01)


def test_jcamp_x_checkpoints_match_point_index(h1_jcamp):
    header, _, _ = _read_jcamp(h1_jcamp)
    first, delta = float(header["FIRSTX"]), float(header["DELTAX"])
    data_lines = h1_jcamp.split("##XYDATA=(X++(Y..Y))\n")[1].splitlines()[:-1]
    for n, line in enumerate(data_lines[:50]):
        assert float(line.split()[0]) == pytest.approx(first + n * 10 * delta, abs=1e-5)


def test_jcamp_y_values_are_integers_scaled_to_a_million(h1_jcamp):
    header, _, _ = _read_jcamp(h1_jcamp)
    assert int(header["MAXY"]) == 1_000_000
