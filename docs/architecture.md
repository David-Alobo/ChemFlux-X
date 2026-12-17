# ChemFlux-X architecture

How the system fits together end to end, as built at the close of Phase 2 (17 December 2026).

Everything below describes code that exists. Where a table or an enum value is in the schema
but nothing uses it yet, it is marked **scaffolded** rather than drawn as a working path.

The diagrams are mermaid, which GitHub renders inline. For slides or printing, PNG renders
of all of them are in [`diagrams/`](diagrams/) — see that folder's README to regenerate.

---

## 1. The whole system

A student never visits ChemFlux-X directly. They click an activity in their VLE, which
launches the tool over LTI 1.3; the tool answers with a session cookie and the app loads.
Marks travel back to the VLE's gradebook over AGS.

```mermaid
graph LR
    subgraph VLE["Moodle 5.3 (the platform)"]
        ACT["Activity<br/>(external tool)"]
        GB["Gradebook<br/>(line item)"]
        PK["JWKS +<br/>token endpoint"]
    end

    subgraph BROWSER["Browser"]
        APP["React app<br/>Ketcher · NMRium"]
    end

    subgraph TOOL["ChemFlux-X"]
        NGINX["nginx"]
        API["FastAPI backend"]
        GRADE["Grading<br/>RDKit"]
        PG[("PostgreSQL")]
        FILES[("Spectra volume")]
    end

    ACT -->|"LTI 1.3 launch"| API
    API -->|"session cookie"| APP
    APP -->|"/api/*"| NGINX --> API
    API --> GRADE
    API --> PG
    API --> FILES
    API -->|"verify · get token"| PK
    API -->|"POST Score"| GB

    style TOOL fill:#eef6f4
    style VLE fill:#fdf3e7
    style BROWSER fill:#eef2fb
```

The launch handshake itself is drawn step by step in [section 3](#3-identity-how-someone-becomes-a-user).

The browser talks only to nginx. `/api` is proxied to the backend, which keeps the session
cookie same-origin and avoids CORS entirely in a deployment. `VITE_API_URL` exists for the
case where the API is on another host, and the client sends `credentials: 'include'` so the
cookie still travels.

---

## 2. Processes and data stores

```mermaid
graph LR
    subgraph compose["docker-compose.yml"]
        FE["frontend<br/>nginx + built assets"]
        BE["backend<br/>uvicorn + FastAPI"]
        DB[("db<br/>postgres:17")]
    end
    VOL1[("pgdata")]
    VOL2[("spectra")]

    FE -->|"/api proxy"| BE
    BE --> DB
    DB --- VOL1
    BE --- VOL2
```

| Piece | What it is | Notes |
|---|---|---|
| `frontend` | nginx serving the Vite build | Also proxies `/api` to the backend |
| `backend` | FastAPI under uvicorn | Holds the tool's RSA signing key |
| `db` | PostgreSQL 17 | SQLite is the default for local dev (`backend/chemflux.db`) |
| `pgdata` | Named volume | Database files |
| `spectra` | Named volume | Uploaded JCAMP files; the DB stores only a storage key |

Spectra are **not** stored in the database. `app/storage.py` writes the bytes to
`settings.storage_dir` under a sanitised key, and `Spectrum.storage_key` points at it. One
file is shared across question versions that reference the same upload.

---

## 3. Identity: how someone becomes a user

There is no sign-in page and no password anywhere in the system. The VLE launch is the only
way in.

```mermaid
sequenceDiagram
    participant S as Student
    participant M as Moodle
    participant T as ChemFlux-X API
    participant DB as Database

    S->>M: clicks the activity
    M->>T: POST /api/lti/login (iss, login_hint, target_link_uri)
    T->>DB: store LtiLogin (state, nonce, TTL 600s)
    T-->>M: 302 to the platform auth endpoint
    M->>T: POST /api/lti/launch (id_token)
    T->>M: fetch JWKS (cached 3600s)
    T->>T: verify signature, iss, aud, exp, nonce
    T->>DB: consume LtiLogin (state used once)
    T->>DB: upsert platform, deployment, resource link
    T->>DB: LtiUserMap (platform_id, lti_sub) -> User
    T-->>S: 302 to the app + signed session cookie (12 h)
```

The session cookie is a compact JWT signed with `session_secret`, HttpOnly, so the page
cannot read it. `GET /api/me` is the only way the frontend learns who it is talking to.

**`CHEMFLUX_DEV_LOGIN=true`** short-circuits all of this: every request becomes one dev
instructor. It is off by default, and `app/main.py` refuses to serve with an ephemeral
session secret unless it is on.

A user is keyed on `(platform registration, LTI sub)`. A registration is one
`(issuer, client_id)` pair, so recreating the tool in Moodle mints a new client ID and
strands every returning student's history. Reconfigure the existing tool rather than
replacing it.

---

## 4. The three LTI flows

```mermaid
graph TB
    subgraph A["Resource link launch — a student answering"]
        A1["id_token<br/>LtiResourceLinkRequest"] --> A2["custom.question_id?"]
        A2 -->|"yes"| A3["#/&lt;id&gt;"]
        A2 -->|"no"| A4["question list"]
    end

    subgraph B["Deep linking — an instructor choosing"]
        B1["id_token<br/>LtiDeepLinkingRequest"] --> B2["#/deeplink picker<br/>(instructor only, 403 otherwise)"]
        B2 --> B3["signed LtiDeepLinkingResponse"]
        B3 -->|"browser form POST, field JWT"| B4["VLE stores question_id<br/>+ creates a line item"]
    end

    subgraph C["AGS — a mark going back"]
        C1["attempt committed"] --> C2["client_credentials<br/>signed client_assertion"]
        C2 --> C3["POST Score to the line item"]
        C3 --> C4["grade_reported true/false/null"]
    end
```

Three things are load-bearing and have tests that fail if they are removed:

- **The deep linking picker is instructor-only in this tool**, not merely in the VLE. A
  platform is not required to have checked, and a student reaching it would see every
  question and be able to sign a response as this tool.
- **The deep link return URL comes from the session, never from a request body.** It arrives
  in a launch the platform signed and is kept in the cookie this tool signs.
- **Staff attempts are not posted.** Moodle answers 400 for anyone who is not a graded
  participant, and an instructor trying a question would be told their mark went missing.

`_report_grade` runs **after** the attempt is committed, on purpose: the attempt is saved
whatever the platform does next. `grade_reported` is `null` when there was no gradebook to
reach, `false` when the platform was asked and refused — the student is told, rather than
left thinking the mark is recorded.

---

## 5. Answering a question

```mermaid
sequenceDiagram
    participant U as Student
    participant APP as React app
    participant API as FastAPI
    participant RD as RDKit
    participant M as Moodle

    APP->>API: GET /api/questions, GET /api/questions/{id}
    Note over APP: answer_key is never in this response
    APP->>API: GET /api/spectra/{id}/file
    U->>APP: draws a structure, presses Check
    APP->>APP: isEmptyStructure() — empty canvas never leaves the browser
    APP->>API: POST /api/questions/{id}/attempts {structure}
    API->>RD: chem.is_empty() — 422 before anything is recorded
    API->>RD: parse_structure, canonical SMILES, InChIKey
    alt InChIKey matches an accepted answer
        RD-->>API: score 1.0, correct
    else
        RD-->>API: weighted consistency checks x partial_cap
    end
    API->>API: commit Attempt
    API->>M: post Score (students only)
    API-->>APP: score, checks, feedback, grade_reported
```

### How a mark is worked out

An exact match by InChIKey is full marks and stops there. Anything else is scored on the
consistency checks — formula, carbon environments, proton environments, mass, and the
structural checks the key records — each carrying a weight. The total is normalised over the
checks that actually ran, so a key that records no ¹³C count does not quietly lose marks, and
multiplied by `partial_cap` so a near miss can never reach 100%.

An empty canvas is refused outright at both layers. A drawing that is merely wrong — an
impossible valence, disconnected pieces — is a real answer and is still marked and recorded.

---

## 6. Workflows

### 6.1 Authoring a question

```mermaid
stateDiagram-v2
    [*] --> draft: POST /api/questions
    draft --> published: POST /publish
    published --> retired: scaffolded
    draft --> in_review: scaffolded (Phase 3)
    note right of draft
        A publish whose key fails stays in draft:
        422, and the report is still saved.
    end note
```

A `PUT` does not appear here because it does not change the status: it creates a new
`QuestionVersion` and leaves the question in draft.

```mermaid
graph LR
    A1["Instructor opens #/author"] --> A2["Write prompt,<br/>formula, answer key"]
    A2 --> A3["POST /api/validate-key<br/>live validation panel"]
    A3 -->|"errors"| A2
    A3 -->|"ok"| A4["Upload JCAMP spectra<br/>POST /questions/{id}/spectra"]
    A4 --> A5["POST /publish"]
    A5 -->|"key revalidated server-side"| A6["status = published"]
    A5 -->|"report.ok false"| A7["422 + errors<br/>report still saved"]
```

Validation runs **twice**: once interactively while authoring, and again inside `publish`,
because the key can change between the two. A failed publish still commits the validation
report, so the author sees why on the next load rather than losing it.

Only the author can publish their own question. Every `PUT` creates a new
`QuestionVersion` rather than editing in place, which is what keeps earlier attempts
meaningful.

### 6.2 Setting up an activity, then a class using it

```mermaid
sequenceDiagram
    actor I as Instructor
    participant M as Moodle
    participant T as ChemFlux-X
    actor S as Student

    Note over I,T: once, per activity
    I->>M: add an External tool activity
    M->>T: LtiDeepLinkingRequest
    T-->>I: picker (instructor only)
    I->>T: choose a question
    T-->>M: signed response: question_id + line item
    M->>M: save custom param, create gradebook column
    I->>M: Save the activity

    Note over S,M: every time, per student
    S->>M: open the activity
    M->>T: LtiResourceLinkRequest (custom.question_id)
    T-->>S: the app, opened on that question
    S->>T: draw, Check
    T->>M: POST Score
    M-->>I: mark in the gradebook
```

### 6.3 A student's session

```mermaid
graph TB
    S1["Launch from the VLE"] --> S2{"session?"}
    S2 -->|"no"| S3["'Sign in through your course'<br/>notice, in place of the app"]
    S2 -->|"yes"| S4["Question loads, spectra render"]
    S4 --> S5["Draw in Ketcher"]
    S5 --> S6{"canvas empty?"}
    S6 -->|"yes"| S7["Nudge by the button.<br/>No request, no attempt, no zero"]
    S7 --> S5
    S6 -->|"no"| S8["POST attempt"]
    S8 --> S9["Feedback scrolls into view"]
    S9 --> S10{"grade_reported"}
    S10 -->|"true / null"| S11["done"]
    S10 -->|"false"| S12["'Your mark was not recorded in the VLE'"]
    S5 --> S13["Retry freely — every attempt is recorded"]
```

### 6.4 Development and release

```mermaid
graph LR
    D1["branch off main"] --> D2["commit"]
    D2 --> D3["push + PR"]
    D3 --> D4["CI: backend · frontend · stack · pages"]
    D4 -->|"fail"| D2
    D4 -->|"green"| D5["merge to main"]
    D5 --> D6["tag v*"]
    D6 --> D7["release: build and push<br/>backend + frontend images to ghcr.io"]
```

CI runs four workflows. The `backend` job is the strict one, and it checks **more than
`backend/`**:

```
uv sync --frozen
uv run ruff check .          uv run ruff format --check .
uv run ruff check ../tools   uv run ruff format --check ../tools
uv run pytest --cov
```

`npm run lint`, `npm test` and `npm run build` cover the frontend; `stack` brings the compose
stack up; `release` fires on a `v*` tag and publishes both images to GHCR.

Running `ruff` over `backend/` alone is not enough to predict CI — `tools/` is checked too.

---

## 7. Data model

```mermaid
erDiagram
    User ||--o{ Attempt : makes
    User ||--o{ Question : authors
    LtiPlatform ||--o{ LtiDeployment : has
    LtiDeployment ||--o{ LtiResourceLink : has
    LtiPlatform ||--o{ LtiUserMap : maps
    LtiUserMap }o--|| User : "maps to"
    LtiResourceLink }o--o| Assignment : "may carry"
    Question ||--o{ QuestionVersion : versions
    Question }o--o| QuestionVersion : current
    QuestionVersion ||--o{ Spectrum : has
    QuestionVersion ||--o{ Attempt : "answered against"
    Question ||--o{ QuestionTag : tagged
    Assignment ||--o{ AssignmentItem : contains
    Course ||--o{ Enrolment : enrols
    Org ||--o{ OrgMember : has
```

**Versioning is the spine of the grading record.** An `Attempt` points at a
`QuestionVersion`, not a `Question`, so editing a question never changes what an earlier
attempt was marked against. `Spectrum` rows are per-version too — one row per version,
sharing a single stored file.

`Course` and `Enrolment` are **populated on every launch**, not scaffolded: `_enrol` in
`routers/lti.py` creates the course from the context claim and records the launching user's
role on it. `Org` is created per registered LTI platform the first time someone launches
from it, and courses hang off it.

`Visibility` governs **discovery and reuse in the bank, not access**. A student launched
into a question reaches it through the resource link whatever its visibility, so narrowing a
question's visibility can never stop a running assignment; `app/visibility.py` holds the
rule and `_can_view` still governs access (published, or the author).

Scaffolded but unused: `QuestionFlag` and `ItemStats` (Phase 3), `TutorMessage` (Phase 4),
and `OrgMember`.

---

## 8. Where the code lives

```
backend/app/
  main.py          app assembly, CORS, router mounting
  config.py        pydantic-settings; env beats .env
  deps.py          current_principal — the session cookie or the dev login
  models.py        SQLAlchemy 2 Mapped models
  schemas.py       request/response models
  storage.py       spectra files on disk
  lti/
    claims.py      claim URIs, LaunchIdentity, question_id_from
    launch.py      id_token verification
    keys.py        platform JWKS fetching and caching
    session.py     the signed session cookie
    toolkey.py     the tool's own RSA key, public JWKS
    ags.py         access tokens, Score posting
    deeplink.py    content items, signed response JWT
    registration.py / register_platform.py   CLI registration
  grading/
    chem.py        RDKit parsing, InChIKey, formula, is_empty
    answer_key.py  the answer key model
    pipeline.py    grade()
    validation.py  author-side key validation
  spectra/         first-order simulator for demo data

frontend/src/
  api.ts           typed client; ApiError carries status + detail
  access.ts        who may see which route
  failure.ts       signed-out vs unreachable vs error
  structure.ts     isEmptyStructure
  route.ts         hash routing, no router library
  reveal.ts        scroll-into-view honouring prefers-reduced-motion
  components/      Ketcher, NMRium, editor, feedback, picker
```

---

## 9. Trust boundaries

```mermaid
graph LR
    B["Browser<br/>untrusted"] -->|"session cookie"| S["FastAPI<br/>enforces everything"]
    P["Platform<br/>trusted after signature check"] -->|"signed id_token"| S
    S -->|"signed client_assertion"| P

    style B fill:#fde8e8
    style S fill:#eef6f4
    style P fill:#fdf3e7
```

The frontend's `access.ts` hides screens a person cannot use; it is **not** a security
boundary and says so in its own header comment. Every authorisation decision is made in the
backend: a student's request to an author route is refused with 403 whatever the page does,
and `answer_key` is never serialised into a student-facing response.

Two secrets the system needs, neither with a default: `session_secret` signs the cookie, and
the tool's RSA private key signs client assertions and deep linking responses. The public
half is served at `/api/lti/jwks`.

---

## 10. Known gaps

- Verified against **Moodle 5.3 only**. Canvas, Blackboard and Brightspace are untried.
- Grade passback **writes one number**. No line-item management, no reading results back, no
  reconciliation if a post fails.
- Deep linking offers **one question or the whole list**; no sets, no editing a choice from
  inside the tool.
- Platforms are registered from the **command line**; no admin UI, no dynamic registration.
- **One click of the deep linking flow is not driven** in verification: Moodle 5 builds the
  activity settings form in JavaScript, so the teacher's final Save cannot be scripted.
- **Only `App.tsx` has a rendering test**, and only for who may see what. The editors and
  viewers are stubbed wherever they appear, so a regression in the NMRium or Ketcher wiring
  still gets through. This is the largest gap in the suite.
- The frontend bundle is large; Ketcher's WebAssembly is inlined and not code-split.
