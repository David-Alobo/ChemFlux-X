# Figures

Publication figures for ChemFlux-X. The `.svg` files are the source; the `.pdf`
and `.png` are exports and should never be edited by hand.

## `system.svg` — the system, end to end

180 mm wide (double column), 76 mm tall. Exports:

| File | Use |
| --- | --- |
| `system.pdf` | the manuscript — vector, Arial subsets embedded, no raster content |
| `system.png` | previews and slides — 2126 × 898 px, 300 dpi |

Draft caption:

> **Figure 1. ChemFlux-X in use.** A student reaches the platform only through their
> virtual learning environment, which launches it over LTI 1.3 with a signed
> `id_token`; no separate account is created. The platform serves a question from the
> bank as spectra and a target formula, the student draws a candidate structure, and
> chemistry-aware grading compares it against the data — canonicalising with RDKit,
> running structural checks, and returning which check failed rather than a bare mark.
> The student redraws against that feedback. Each attempt is recorded and its score is
> posted back to the gradebook over LTI AGS. Instructors use the same boundary in the
> other direction (dashed): deep linking lets them pick a question when they set up the
> activity.

### Why it is drawn this way

The document in [`../../docs/architecture.md`](../../docs/architecture.md) shows every
handshake step across twelve diagrams. That is reference material for developers. This
figure drops the handshakes and keeps what a reader needs to understand the claim: the
institutional boundary, the answer loop, and the fact that the mark returns with a
reason attached.

### Accessibility

Colour never carries meaning alone. The instructor path is dashed, the student path
solid, and every box is labelled, so the figure survives greyscale printing.

The three hues plus ink were chosen by search over the Okabe & Ito (2008) and Paul Tol
qualitative palettes, maximising the smallest pairwise separation across normal vision
and all three dichromacies, subject to every colour reaching WCAG 3:1 against white.
Four colour-coded categories could not clear those floors at printable contrast (the
best four-way set reached 0.95 of the floor), which is why the instructor path is
distinguished by line style instead of a fourth colour. The chosen set clears every
floor with 1.34× headroom.

`check_palette.py` is the check; `palette-check.txt` is its output, regenerated on every
render. It exits non-zero if any pair stops being safe.

## Regenerating

```bash
cd paper/figures
./render.sh                      # needs Inkscape 1.x; INKSCAPE=/path/to/inkscape to override
```

`render.sh` runs the palette check first and stops if it fails.
