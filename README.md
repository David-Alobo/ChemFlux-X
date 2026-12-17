# ChemFlux-X

[![backend](https://github.com/David-Alobo/ChemFlux-X/actions/workflows/backend-tests.yml/badge.svg)](https://github.com/David-Alobo/ChemFlux-X/actions/workflows/backend-tests.yml)
[![frontend](https://github.com/David-Alobo/ChemFlux-X/actions/workflows/frontend.yml/badge.svg)](https://github.com/David-Alobo/ChemFlux-X/actions/workflows/frontend.yml)
[![stack](https://github.com/David-Alobo/ChemFlux-X/actions/workflows/stack.yml/badge.svg)](https://github.com/David-Alobo/ChemFlux-X/actions/workflows/stack.yml)

ChemFlux-X is an open platform for learning chemistry: a shared, quality-checked question bank,
structure-elucidation practice on real and simulated spectra, and chemistry-aware grading that
explains *why* an answer is wrong. It plugs into existing learning management systems (Moodle,
Canvas) through LTI 1.3 rather than replacing them.

![Phase 0: spectra in NMRium, answer drawn in Ketcher, graded feedback](docs/phase0-screenshot.png)

A student is given a formula and its spectra, draws a structure, and gets back a mark together
with the reason for it: which check failed, and what in the data the drawing contradicts.

**Try it in two commands:** `cp .env.example .env && docker compose up --build`, then open
<http://localhost:5173>. The sample problem is seeded on first start.

### Background

Some of the biggest challenges facing the field of chemistry include a lack of access to
resources and information, a lack of diversity in the field, lack of funding for research, and
poor industrialization majorly in third world countries, thereby, leaving us with limited
opportunities. Additionally, there is a lack of public interest and awareness of chemistry, and
a lack of collaboration between chemists. These challenges can make it difficult for chemists
to make progress in their research and teaching which in turn has a great impact on
socio-economic growth.

This project seeks to address some of those challenges with ChemFlux-X, for the
**Democratization of Chemistry**.

### Introduction

Democratizing chemistry involves removing barriers to access and use of chemistry labs, tools,
and knowledge. This can include making chemistry tools and information available online,
providing open access to chemistry labs, encouraging collaborations between chemists, and using
social media to help spread chemistry knowledge. It also involves making sure that chemists
from all backgrounds are represented in the field, creating an environment that welcomes and
supports diverse viewpoints, and ensuring that everyone has the opportunity to learn and use
chemistry.

## What it does (Phase 0)

- **Structure-elucidation problems**: formula + ¹H/¹³C NMR (shown in [NMRium](https://github.com/cheminfo/nmrium)), plus IR/MS clues.
- **Draw the answer** in [Ketcher](https://github.com/epam/ketcher) (runs fully in the browser).
- **RDKit grading** that goes beyond right/wrong:
  - exact match by InChIKey (any SMILES form, stereo ignored or strict);
  - consistency with the data: formula, number of ¹³C and ¹H environments (topological symmetry), molecular ion, required fragments (SMARTS);
  - partial credit with targeted feedback, capped below full marks;
  - a structure that fits *all* the data but isn't the key is **flagged for instructor review**, not marked wrong.
- **Publish-time validation** of answer keys, so a broken question never reaches students (unparseable SMILES, formula mismatch, impossible signal counts, wrong M⁺, fragments missing from the answer).
- **Versioned questions**: edits create a new version; attempts keep pointing at the version they were graded against.
- **Simulated spectra are labelled** as such everywhere.

## Authoring (Phase 1)

Open **Author** in the top bar, or go straight to `#/author`.

- **Write a question** — title, Markdown prompt, formula, accepted answers as SMILES, observed ¹³C/¹H/MS data, and required fragments as SMARTS with the hint shown when one is missing.
- **See the validation report as you type.** It is debounced against `POST /api/validate-key`, so the answer key is checked before anything is saved. Errors block publishing; warnings do not, and the difference is kept visible because the common warning — fewer observed signals than environments — is often correct.
- **Attach spectra**: JCAMP-DX upload, with the kind, a simulated flag and a source. Extension and size are checked before the upload starts rather than after 20 MB has crossed the wire.
- **Publish** only when the key validates; the button stays disabled and says why.

Screens are addressed by URL hash (`#/author`, `#/author/new`, `#/author/12`), so a draft can
be linked to. There is no router library: three screens did not justify adding one to a bundle
this size, and `parseRoute` is a pure function with its own tests.

## How a mark is worked out

An exact match by InChIKey is full marks and stops there. Anything else is scored on the
consistency checks, each carrying a weight from the answer key, and the total is multiplied by
`partial_cap` so a near miss can never reach 100%.

The sample problem (4-methoxyacetophenone, C₉H₁₀O₂) weights formula 0.20, ¹³C environments
0.20, ¹H environments 0.15, molecular ion 0.10 and three required fragments 0.35 between them,
with `partial_cap` 0.8. Three submissions, graded by the code in `app/grading/pipeline.py`:

| Submission | Checks passed | Score |
|---|---|---|
| `COc1ccc(C(C)=O)cc1` — the answer | exact match, no checks needed | **100%** |
| `COC(=O)c1ccc(C)cc1` — the ester isomer | formula, ¹³C, ¹H, MS, 1 of 3 fragments | **61%** |
| `COc1cccc(C(C)=O)c1` — the meta isomer | formula, MS, 2 of 3 fragments | **43%** |
| `CCO` — ethanol | none | **0%** |

Each failed check carries its own feedback, written by the question's author, which is the part
that does the teaching:

> **¹³C environments** — Your structure has 9 distinct carbon environments; the ¹³C spectrum
> shows 7.
>
> **Para-disubstituted benzene ring** — The aromatic region shows two 2H doublets. What
> substitution pattern gives that?

A structure that passes *every* check but is not the answer key is marked `needs_review` rather
than wrong: it may be a genuine alternative the author did not think of.

Two things to know before relying on the numbers. The molecular-ion check is not independent of
the formula check — same composition, same exact mass — so a submission with the right formula
collects both, and the formula is usually printed in the question anyway. And the environment
counts are topological (see *Known limitations*). Treat the weights as a starting point to tune
per question, not as a calibrated scheme.

## Layout

```
chemflux-x/
├── backend/            FastAPI + RDKit + SQLAlchemy/Alembic, managed with uv
│   ├── app/grading/    answer key model, grading pipeline, publish-time validation
│   ├── app/spectra/    simple 1D NMR simulation + JCAMP-DX writer
│   ├── app/routers/    REST API
│   ├── migrations/     Alembic
│   └── tests/          pytest (grading + API)
├── frontend/           React + Vite + TypeScript, NMRium + Ketcher
├── legacy/             original HTML/CSS mockup, kept for design reference
├── docs/
├── .github/workflows/  CI: backend, frontend, whole-stack smoke test; CD: release images
├── .env.example        settings for docker compose (copy to .env)
└── docker-compose.yml  Postgres + API + web app
```

## Quick start (local, no Docker)

Requirements: [uv](https://docs.astral.sh/uv/), Node.js 22+. No database to install: the
backend defaults to SQLite, and no `.env` is needed to get going.

```bash
# backend
cd backend
cp .env.example .env            # optional; the defaults work without it
uv sync                         # creates .venv from uv.lock
uv run alembic upgrade head     # SQLite by default (backend/chemflux.db)
uv run python -m app.seed       # adds the sample problem with simulated spectra
uv run uvicorn app.main:app --reload --port 8000
# API docs: http://localhost:8000/docs

# frontend (second terminal)
cd frontend
npm ci
npm run dev                     # http://localhost:5173
```

## Tests

Backend tests use pytest and live in `backend/tests/`:

```
tests/
├── conftest.py            temp SQLite + storage, fresh schema per test, `as_user` fixture
├── unit/                  pure functions, no database (~0.3 s)
│   ├── test_chem.py         parsing, InChIKey/stereo, formulae, DBE, symmetry counts, mass, SMARTS
│   ├── test_grading.py      exact match, partial credit, caps, feedback, review flagging
│   ├── test_validation.py   publish-time answer-key checks
│   ├── test_answer_key.py   schema defaults and validation
│   ├── test_simulate.py     multiplets, peak positions, JCAMP-DX round trip
│   └── test_storage.py      sanitised names, path traversal
└── integration/           FastAPI + database
    ├── test_api.py          question lifecycle, versioning, spectra upload, attempts
    └── test_permissions.py  drafts, answer keys and edits are author-only
```

```bash
cd backend
uv run pytest                 # everything
uv run pytest -m unit         # fast unit tests only
uv run pytest -m integration  # API + database
uv run pytest --cov           # with coverage report
uv run ruff check . && uv run ruff format --check .
```

Frontend tests use [Vitest](https://vitest.dev/) and live in `frontend/tests/`, mirroring
`backend/tests/`. The logic sits in plain importable modules rather than inside components,
which is what makes it testable without a DOM:

```
frontend/
├── src/
│   ├── api.ts            typed client for the backend
│   ├── answerKey.ts      form fields <-> AnswerKey, and the upload pre-checks
│   ├── result.ts         how a graded attempt is presented
│   ├── route.ts          which screen a URL hash names
│   └── spectra.ts        which spectra go to NMRium, and under what file name
└── tests/
    ├── api.test.ts       request shape, MOL blocks through JSON, error messages
    ├── answerKey.test.ts blank vs zero, fragments, weights, file checks
    ├── result.test.ts    correct / review / partial, score as a percentage
    ├── route.test.ts     parsing and round-tripping every route
    └── spectra.test.ts   filtering, the simulated badge, path-safe file names
```

`tsconfig.test.json` type-checks the tests; `tsconfig.app.json` covers `src/` only, so the
production build never compiles test code.

```bash
cd frontend
npm test            # vitest run
npm run test:watch  # vitest in watch mode
npm run lint        # oxlint
npm run build       # tsc -b && vite build, so this type-checks too
```

The React components themselves are not rendered in tests: that needs jsdom plus stubs for
Ketcher and NMRium, which is a Phase 1 job.

## Continuous integration

Four workflows in `.github/workflows/`:

| Workflow | Runs on | What it does |
|---|---|---|
| `backend-tests.yml` | changes under `backend/` | `ruff check`, `ruff format --check`, `pytest --cov` |
| `frontend.yml` | changes under `frontend/` | `npm ci`, `oxlint`, `vitest run`, `tsc -b && vite build`, uploads the bundle |
| `stack.yml` | every push to `main` and every PR | `docker compose up --wait`, then checks the API is migrated, seeded and serving spectra, and that the web app is up |
| `release.yml` | a pushed `v*` tag | builds both images and publishes them to this repository's GitHub Container Registry |

`stack.yml` is the one that catches what the others cannot: a broken Dockerfile, a migration
that only works on SQLite, a compose variable nobody substituted. There is no deployment target
yet, so `release.yml` publishes images rather than deploying; adding a deploy means one more job
with `needs: images`.

A `.gitattributes` checks every text file out with LF, so a clone on Windows does not fail
`ruff format --check` in CI over line endings alone.

## With Docker

```bash
cp .env.example .env     # once; compose reads it automatically
docker compose up --build
# web app http://localhost:5173, API http://localhost:8000/docs
```

Compose refuses to start without a `.env`, by design: the Postgres password used to be written
into `docker-compose.yml`, and a committed password in a public repository is worse than a
missing one. See `.env.example` for what to set and `## Configuration` below for the rest.

## Configuration

Two `.env.example` files, for the two ways of running it:

- **`.env.example`** (repository root) → copy to `.env` for `docker compose`: Postgres
  credentials, published ports, CORS origins.
- **`backend/.env.example`** → copy to `backend/.env` for running the API on its own. Entirely
  optional; every line is commented out, because the defaults need no setup.

Both are git-ignored once copied. Backend settings are environment variables prefixed
`CHEMFLUX_`:

| Variable | Default | |
|---|---|---|
| `CHEMFLUX_DATABASE_URL` | `sqlite:///backend/chemflux.db` | e.g. `postgresql+psycopg://user:pass@host/db` |
| `CHEMFLUX_STORAGE_DIR` | `backend/storage` | where uploaded JCAMP-DX files live |
| `CHEMFLUX_CORS_ORIGINS` | `["http://localhost:5173"]` | JSON list |
| `CHEMFLUX_PUBLIC_BASE_URL` | empty (relative `/api/...` links) | set only if the API is on another host |

Frontend: in development the Vite server forwards `/api` to `http://127.0.0.1:8000` (override with
`CHEMFLUX_API_PROXY`); in Docker, nginx does the same. Set `VITE_API_URL` only to call an API on
another host (see `frontend/.env.example`).

## API (Phase 0)

| Method | Path | |
|---|---|---|
| GET | `/api/questions` | published questions + your drafts |
| GET | `/api/questions/{id}` | student view (no answer key) |
| GET | `/api/questions/{id}/author` | author view with answer key + validation report |
| POST | `/api/questions` | create (draft, validated) |
| PUT | `/api/questions/{id}` | edit → new version |
| POST | `/api/questions/{id}/publish` | publish if the answer key validates |
| POST | `/api/questions/{id}/spectra` | upload a JCAMP-DX file (multipart) |
| GET | `/api/spectra/{id}/file` | download a spectrum |
| POST | `/api/questions/{id}/attempts` | grade a structure (SMILES or MOL block) |
| POST | `/api/validate-key` | dry-run answer-key validation |

**Auth is a placeholder in Phase 0**: every request acts as a single dev instructor
(`app/deps.py`). Phase 2 replaces this with users from LTI launches.

### Answer key example

```json
{
  "accepted": ["COc1ccc(C(C)=O)cc1"],
  "formula": "C9H10O2",
  "stereo": "ignore",
  "observed": { "c13_signals": 7, "h1_signals": 4, "ms_mz": 150 },
  "required_fragments": [
    { "smarts": "[#6][CX3](=O)[#6]", "label": "Ketone carbonyl",
      "feedback": "Look again at the IR band near 1675 cm-1…" }
  ],
  "partial_cap": 0.8,
  "allow_alternatives": true
}
```

## Roadmap

| Phase | Scope |
|---|---|
| **0 (done)** | Repo layout, data model, RDKit grading + validation, NMRium + Ketcher problem page, sample problem |
| **1 (done)** | Question editor UI, JCAMP upload UI, author view of the validation report |
| 2 | LTI 1.3 launch + deep linking + AGS grade passback; Moodle in docker-compose |
| 3 | Sharing/visibility, review queue, flags, item statistics |
| 4 | Tutor agent with graded hints over the spectra |
| 5 | Problem generator (PubChem/GDB → predicted spectra → difficulty by molecular complexity / assembly index) |

## Known limitations

- Environment counts are **topological**: diastereotopic protons are not distinguished and accidental overlap isn't modelled. Answer keys should record what the spectrum actually shows; validation warns when that differs from the structure.
- The built-in simulator is first-order only (Lorentzian lines, no roofing or strong coupling). It's for demo data; use real spectra for teaching where possible.
- The frontend bundle is large (Ketcher's WebAssembly is inlined). Code-splitting the editor and viewer is a Phase 1 task.
- Ketcher is pinned to 3.14.x because 3.21 requires Node ≥ 24.20.
- **Authentication is a placeholder.** Every request acts as one dev instructor (`app/deps.py`). Nothing here is ready to face students until LTI launches land in Phase 2.
- The molecular-ion check is not independent of the formula check: same composition, same exact mass. A question that prints the formula in its prompt is handing the student 0.30 of the 1.00 before they draw anything. Worth re-weighting per question.
- Frontend tests cover the logic modules only. Nothing renders a component, so a regression in the markup or in the NMRium/Ketcher wiring would get through.

## Licence

[MIT](LICENSE) — open source, permissive, and compatible with everything this depends on.

Third-party: NMRium (MIT), Ketcher (Apache-2.0), RDKit (BSD-3-Clause).
