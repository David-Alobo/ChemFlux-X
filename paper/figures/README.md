# Figures

Publication figures for ChemFlux-X. The `.svg` files are the source; the `.pdf`
and `.png` are exports and should never be edited by hand.

## `system.svg` — the system, end to end

180 mm wide (double column), 100 mm tall. Exports:

| File | Use |
| --- | --- |
| `system.pdf` | the manuscript — vector, Arial subsets embedded, no raster content |
| `system.png` | previews and slides — 2126 × 1181 px, 300 dpi |

Draft caption:

> **Figure 1. ChemFlux-X in use.** A student reaches the platform only through their
> virtual learning environment, which launches it over LTI 1.3 with a signed `id_token`;
> no separate account is created. The platform serves a question from the bank as spectra
> and a molecular formula, and the student draws a candidate structure. Grading runs four
> stages in order: the structure is parsed and sanitised, an unparseable drawing scoring
> zero with the parse error as its feedback; its InChIKey is compared against the accepted
> answers, a match taking full marks; otherwise it is checked for consistency with the
> data, earning weighted partial credit on molecular formula, counts of distinct
> ¹³C and ¹H environments, and required substructures expressed as SMARTS (the
> molecular ion is reported but carries no weight, as it is not evidence independent of
> the formula); and a structure that passes every check without being an accepted answer
> is sent to the instructor for review rather than marked wrong. Feedback names the check
> that failed, so the student redraws against a specific contradiction with the data. Each
> attempt is recorded and its score posted back to the gradebook over LTI AGS. Instructors
> cross the same boundary in the other direction (dashed): deep linking lets them pick a
> question when they set up the activity.

### Why it is drawn this way

The document in [`../../docs/architecture.md`](../../docs/architecture.md) shows every
handshake step across twelve diagrams. That is reference material for developers. This
figure drops the handshakes and keeps what a reader needs to understand the claim: the
institutional boundary, the answer loop, and the fact that the mark returns with a reason
attached.

The grading column is given the most space because it is the part that is not standard
LTI plumbing. It follows `backend/app/grading/pipeline.py` stage by stage, including the
decisions a reader would otherwise have to take on trust: that the molecular ion is
checked but unweighted, and that a consistent structure which is not the expected answer
goes to review rather than being marked wrong. **If that pipeline changes, the figure must
change with it** — there is no check that enforces this.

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
