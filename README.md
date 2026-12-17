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

## Signing in (Phase 2)

Until now every request acted as one dev instructor. An **LTI 1.3 launch** from a VLE now
sets a real session, and the authoring screens are instructor-only.

The flow, once an administrator has registered the tool in Moodle:

1. A student opens the activity. Moodle calls `POST /api/lti/login` with its issuer and a
   login hint; the tool records a `state` and a `nonce` and redirects to Moodle's auth URL.
2. Moodle authenticates the person and posts a signed `id_token` back to `/api/lti/launch`.
3. The token is verified, the launching user is mapped to a local row, and a signed session
   cookie is set.

What a launch is checked against, in order: the **signature**, against the platform's
published JWKS (RS256 family only, keys cached and refetched on an unknown `kid`); the
**audience**, which must be this tool's `client_id`; the **issuer**, looked up as a registered
platform rather than taken on trust; **exp/iat**, with a small skew allowance; the **nonce**,
which must answer the login in flight; and the **deployment id**, which must be one registered
for that platform. The login row is consumed on first use, so a captured token cannot be
replayed.

Roles come from the LTI roles claim. Instructor, ContentDeveloper and Administrator are staff;
**anything unrecognised is a student**, so a role this tool has not heard of can never reach an
answer key. `GET /api/me` is how the frontend knows whether to offer the authoring screens --
the session is an HttpOnly cookie the page cannot read. That is presentation only: the backend
returns 403 regardless of what the page shows.

### Registering a platform

A launch is refused unless its issuer, client id and deployment id are all registered. There
is no admin UI; there is a command:

```bash
cd backend
# Moodle: the three endpoint URLs are derived from the site URL
uv run python -m app.register_platform \
    --issuer https://moodle.example.org \
    --client-id AbCdEf123 \
    --deployment-id 1

uv run python -m app.register_platform --list
```

Any other VLE needs its own `--auth-login-url`, `--auth-token-url` and `--jwks-url`, which its
registration page shows. Re-running updates rather than duplicates, so it is also how to fix a
platform whose URLs have moved.

The issuer must be exactly the `iss` the platform puts in its tokens. A trailing slash is
stripped; scheme and port are not, because the lookup is an exact match.

**[docs/lti-testing.md](docs/lti-testing.md) has the whole procedure against a real Moodle**,
both halves of the registration, the claims a real launch carries, and what each failure
message means. It is a transcript of a run, not a plan; `tools/moodle/` has the scripts.

### Running it without a VLE

`CHEMFLUX_DEV_LOGIN=true` makes every request act as one dev instructor, which is what makes
the app usable with nothing attached. **It is also what makes it unsafe to expose**: anyone who
can reach it is an instructor and can read every answer key. So it is **off unless you ask for
it** — an insecure mode is opt-in, and a default that works is a default nobody replaces. Both
`.env.example` files turn it on, because both describe a laptop.

Off, an unauthenticated request gets 401 and a launch is the only way in. That needs a signing
key, and there is no default one — a key committed to a public repository is a key everybody
has. Unset, the API generates one per process, which is fine until you restart or run a second
worker, so it refuses to serve in that state:

```bash
CHEMFLUX_SESSION_SECRET=$(python -c "import secrets; print(secrets.token_urlsafe(32))") \
uv run uvicorn app.main:app --port 8000
```

With `dev_login` on it starts without one and logs a warning naming the risk, every time.

### Sending a mark back (AGS)

When the activity accepts grades, a student's score goes to the VLE's gradebook as well as
this app's database. Moodle says where in the launch, as an
`lti-ags/claim/endpoint` claim carrying a line item URL; the tool stores that against the
resource link and posts a Score to it after each attempt.

Asking for the access token means signing a JWT with a key of this tool's own, so grade
passback -- unlike a launch -- needs one:

```bash
cd backend
openssl genpkey -algorithm RSA -pkeyopt rsa_keygen_bits:2048 -out lti-private-key.pem
# then CHEMFLUX_LTI_PRIVATE_KEY_FILE=lti-private-key.pem, or _PRIVATE_KEY inline
```

`GET /api/lti/jwks` serves the public half for the platform to fetch, or export it with
`openssl pkey -pubout` for a platform that wants it pasted in. `*.pem` is git-ignored;
generate one per deployment.

Three things are deliberate:

- **The attempt is committed before the score is posted.** A gradebook that refuses, or a VLE
  that is down, must not cost a student their work.
- **The student is told.** Each attempt comes back with `grade_reported`: `true` accepted,
  `false` refused, `null` nothing to post to. A refusal shows as a line in the feedback panel;
  the panel is otherwise identical to one whose mark was recorded, so silence would read as
  success.
- **No passback for staff.** An instructor trying their own question is not a submission, and
  Moodle refuses a score for anyone who is not a graded participant anyway.

Access tokens are cached per platform and scope until a minute before they expire, and a 401
from the score endpoint is retried once with a fresh one.

### Choosing what an activity opens (Deep Linking)

By default every launch lands on the question list. Deep linking lets an instructor point one
activity at one question, which is what a weekly exercise usually wants.

It runs once, when they add the activity. The VLE sends an `LtiDeepLinkingRequest` rather
than a resource link request; the launch lands on a picker instead of the app; the question
they choose goes back as a signed `LtiDeepLinkingResponse`, which the browser posts to the
VLE. The VLE then stores `question_id` as a custom parameter against that link and sends it
on every launch, so students land on `#/<id>`.

The content item asks for a gradebook column at the same time, so an activity created this
way can take a grade back without anyone having to switch it on afterwards.

Two things are load-bearing:

- **The picker is instructor-only in this tool, not only in the VLE.** A platform is not
  required to have checked, and a student who reached it would be shown every question and
  given a way to sign a response as this tool. The launch refuses with 403.
- **The return URL comes from the session, never from the request.** It arrives in a launch
  the platform signed and is kept in the cookie this tool signs, so nothing a later caller
  says can redirect a signed response.

An instructor can still edit the custom parameter by hand in the VLE's activity settings.
Anything that is not a positive integer is ignored and the activity falls back to the
question list, rather than breaking for a whole class over a typo.

### Not yet

Phase 2 is done. Phase 3 is sharing and visibility, the review queue, and item statistics.

## How a mark is worked out

An exact match by InChIKey is full marks and stops there. Anything else is scored on the
consistency checks, each carrying a weight from the answer key, and the total is multiplied by
`partial_cap` so a near miss can never reach 100%.

The sample problem (4-methoxyacetophenone, C₉H₁₀O₂) weights formula 0.20, ¹³C environments
0.25, ¹H environments 0.20 and three required fragments 0.35 between them, with `partial_cap`
0.8. The molecular ion is checked and reported but carries no weight: a key cannot be published
unless its m/z matches the formula, so the formula check already covers it. Four submissions,
graded by the code in `app/grading/pipeline.py`:

| Submission | Checks passed | Score |
|---|---|---|
| `COc1ccc(C(C)=O)cc1` — the answer | exact match, no checks needed | **100%** |
| `COC(=O)c1ccc(C)cc1` — the ester isomer | formula, ¹³C, ¹H, MS, 1 of 3 fragments | **61%** |
| `COc1cccc(C(C)=O)c1` — the meta isomer | formula, MS, 2 of 3 fragments | **35%** |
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

One thing to know before relying on the numbers: the environment counts are topological (see
*Known limitations*), so a structure can fail a count for a reason the spectrum does not show.
Treat the weights as a starting point to tune per question, not as a calibrated scheme.

## Layout

```
chemflux-x/
├── backend/            FastAPI + RDKit + SQLAlchemy/Alembic, managed with uv
│   ├── app/grading/    answer key model, grading pipeline, publish-time validation
│   ├── app/lti/        LTI 1.3: claims, platform keys, launch verification, the session
│   ├── app/spectra/    simple 1D NMR simulation + JCAMP-DX writer
│   ├── app/routers/    REST API
│   ├── migrations/     Alembic
│   └── tests/          pytest (grading + API)
├── frontend/           React + Vite + TypeScript, NMRium + Ketcher
├── legacy/             original HTML/CSS mockup, kept for design reference
├── docs/               lti-testing.md: launching from a real Moodle
├── tools/moodle/       scripts that set up Moodle and drive a real launch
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
cp .env.example .env            # needed: it turns dev_login on for local work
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
│   ├── test_lti_claims.py   role mapping, and the display-name fallbacks
│   ├── test_lti_session.py  the session cookie: tampering, expiry, alg=none
│   ├── test_simulate.py     multiplets, peak positions, JCAMP-DX round trip
│   └── test_storage.py      sanitised names, path traversal
└── integration/           FastAPI + database
    ├── test_api.py          question lifecycle, versioning, spectra upload, attempts
    ├── test_auth.py         dev login on and off, staff-only routes, /api/me
    ├── test_lti_launch.py   a whole launch, then one broken claim at a time
    ├── test_registration.py registering a platform, and the command that does it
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
`backend/tests/`. Most of the logic sits in plain importable modules rather than inside
components, which is what makes it testable without a DOM; those run in Vitest's `node`
environment. `App.test.tsx` renders, and asks for jsdom with a `@vitest-environment` docblock
of its own, stubbing Ketcher and NMRium so no test loads a WebAssembly bundle:

```
frontend/
├── src/
│   ├── access.ts         what to show a student, an instructor, or someone unknown
│   ├── api.ts            typed client for the backend
│   ├── answerKey.ts      form fields <-> AnswerKey, and the upload pre-checks
│   ├── result.ts         how a graded attempt is presented
│   ├── route.ts          which screen a URL hash names
│   └── spectra.ts        which spectra go to NMRium, and under what file name
└── tests/
    ├── access.test.ts    who sees the authoring screens, and what the rest are told
    ├── api.test.ts       request shape, MOL blocks through JSON, error messages
    ├── answerKey.test.ts blank vs zero, fragments, weights, file checks
    ├── result.test.ts    correct / review / partial, score as a percentage
    ├── route.test.ts     parsing and round-tripping every route
    ├── spectra.test.ts   filtering, the simulated badge, path-safe file names
    └── App.test.tsx      what the page offers a student, an instructor and someone
                          unidentified, and that the Author link goes there (jsdom)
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
| POST | `/api/questions/{id}/attempts` | grade a structure (SMILES or MOL block), and pass the score back |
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

## Architecture

[docs/architecture.md](docs/architecture.md) is the end-to-end picture: components and
processes, the LTI identity model and its three flows, the grading path, the authoring and
teaching workflows, the data model, trust boundaries and the known gaps.

## Roadmap

| Phase | Scope |
|---|---|
| **0 (done)** | Repo layout, data model, RDKit grading + validation, NMRium + Ketcher problem page, sample problem |
| **1 (done)** | Question editor UI, JCAMP upload UI, author view of the validation report |
| 2 | ~~LTI 1.3 launch~~, ~~verified against real Moodle~~, ~~AGS grade passback~~, ~~deep linking~~ -- done |
| 3 (next) | Sharing/visibility, review queue, flags, item statistics |
| 4 | Tutor agent with graded hints over the spectra |
| 5 | Problem generator (PubChem/GDB → predicted spectra → difficulty by molecular complexity / assembly index) |

## Known limitations

- Environment counts are **topological**: diastereotopic protons are not distinguished and accidental overlap isn't modelled. Answer keys should record what the spectrum actually shows; validation warns when that differs from the structure.
- The built-in simulator is first-order only (Lorentzian lines, no roofing or strong coupling). It's for demo data; use real spectra for teaching where possible.
- The frontend bundle is large (Ketcher's WebAssembly is inlined). Code-splitting the editor and viewer is a Phase 1 task.
- Ketcher is pinned to 3.14.x because 3.21 requires Node ≥ 24.20.
- **`CHEMFLUX_DEV_LOGIN=true` makes every request one dev instructor** (`app/deps.py`), so anyone reaching it reads every answer key. It is off by default and both `.env.example` files turn it on, so a local stack is open by design and nothing else is. If you copy an example file towards a deployment, that line is the one to delete.
- **Grade passback writes one number.** A Score is posted to the line item the launch named; there is no line-item management, no reading results back, and no reconciliation if a post fails -- the warning in the log and `grade_reported: false` on the attempt are all there is.
- **Deep linking offers one question or the whole list.** A content item is a single `ltiResourceLink`; there is no way to attach a set of questions, no editing an activity's choice from inside this tool, and nothing is remembered about what a course already uses.
- **Platforms are registered from the command line** (`python -m app.register_platform`). There is no admin UI and no dynamic registration, so an administrator needs shell access to the backend.
- **A new client ID strands everyone's history.** Local users are keyed on (platform registration, LTI `sub`), and a registration is one (issuer, client ID) pair. If an administrator deletes and recreates the tool in Moodle, Moodle mints a fresh client ID, so every returning student becomes a new local user with no attempts and, because the old row still holds the address, no email. Reconfigure the existing tool rather than replacing it; observed in verification, not yet handled.
- **The launch is verified against Moodle 5.3 and nothing else.** A student and a teacher launch were driven end to end on 17 December 2026, roles, the instructor gate, grade passback into the real gradebook and a deep linking round trip included ([docs/lti-testing.md](docs/lti-testing.md) is the run). Canvas, Blackboard and Brightspace are untried, and so is anything that sends more than one role or a launch with the name and email claims suppressed.
- **One click of the deep linking flow is not driven.** Moodle 5 builds the activity settings form in JavaScript, so the teacher's final "Save" cannot be scripted. The verification writes the value Moodle's own return page says it will write, then launches the real activity with it; the click between those two is the gap.
- **Only `App.tsx` is covered by a rendering test**, and only for who may see what. The editors and viewers (`QuestionEditor`, `SpectraManager`, `SpectraViewer`, `StructureEditor`) are stubbed wherever they appear, so a regression inside one of them, or in the NMRium/Ketcher wiring, still gets through.

## Licence

[MIT](LICENSE) — open source, permissive, and compatible with everything this depends on.

Third-party: NMRium (MIT), Ketcher (Apache-2.0), RDKit (BSD-3-Clause).
