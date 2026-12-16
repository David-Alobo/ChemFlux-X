# ChemFlux-X

ChemFlux-X is an open platform for learning chemistry: a shared, quality-checked question bank,
structure-elucidation practice on real and simulated spectra, and chemistry-aware grading that
explains *why* an answer is wrong. It plugs into existing learning management systems (Moodle,
Canvas) through LTI 1.3 rather than replacing them.

![Phase 0: spectra in NMRium, answer drawn in Ketcher, graded feedback](docs/phase0-screenshot.png)

### Background

Some of the biggest challenges facing the field of chemistry include a lack of access to resources and information, a lack of diversity in the field, lack of funding for research, and poor industrialization majorly in third world countries, thereby, leaving us with limited opportunities. Additionally, there is a lack of public interest and awareness of chemistry, and a lack of collaboration between chemists. These challenges can make it difficult for chemists to make progress in their research and teaching which in turn has a great impact on socio-economic growth.

This project seeks to address some of those challenges with ChemFlux-X, for the <b>Democratization of Chemistry</b>.

### Introduction

Democratizing chemistry involves removing barriers to access and use of chemistry labs, tools, and knowledge. This can include making chemistry tools and information available online, providing open access to chemistry labs, encouraging collaborations between chemists, and using social media to help spread chemistry knowledge. It also involves making sure that chemists from all backgrounds are represented in the field, creating an environment that welcomes and supports diverse viewpoints, and ensuring that everyone has the opportunity to learn and use chemistry.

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
└── docker-compose.yml  Postgres + API + web app
```

## Quick start (local, no Docker)

Requirements: [uv](https://docs.astral.sh/uv/), Node.js 22+.

```bash
# backend
cd backend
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

CI runs lint and the full suite on every push that touches `backend/`
(`.github/workflows/backend-tests.yml`).

## With Docker

```bash
docker compose up --build
# web app http://localhost:5173, API http://localhost:8000/docs
```

## Configuration

Backend settings are environment variables prefixed `CHEMFLUX_` (or a `backend/.env` file):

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
| 1 | Question editor UI, JCAMP upload UI, author view of validation report |
| 2 | LTI 1.3 launch + deep linking + AGS grade passback; Moodle in docker-compose |
| 3 | Sharing/visibility, review queue, flags, item statistics |
| 4 | Tutor agent with graded hints over the spectra |
| 5 | Problem generator (PubChem/GDB → predicted spectra → difficulty by molecular complexity / assembly index) |

## Known limitations

- Environment counts are **topological**: diastereotopic protons are not distinguished and accidental overlap isn't modelled. Answer keys should record what the spectrum actually shows; validation warns when that differs from the structure.
- The built-in simulator is first-order only (Lorentzian lines, no roofing or strong coupling). It's for demo data; use real spectra for teaching where possible.
- The frontend bundle is large (Ketcher's WebAssembly is inlined). Code-splitting the editor and viewer is a Phase 1 task.
- Ketcher is pinned to 3.14.x because 3.21 requires Node ≥ 24.20.

## Licence

To be decided by the project owner. Third-party: NMRium (MIT), Ketcher (Apache-2.0), RDKit (BSD-3-Clause).
