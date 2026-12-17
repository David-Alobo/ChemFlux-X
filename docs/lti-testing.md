# Testing a launch against a real Moodle

The LTI code has thorough tests, but they are tests against a platform *this repository
invented*: `backend/tests/integration/test_lti_launch.py` generates an RSA key, serves it as
a JWKS and mints its own tokens. A fake platform agrees with our reading of the specification
by construction, so it cannot find the places where that reading is wrong. Real Moodle can.

**This procedure has been executed.** It was run on 17 December 2026 against Moodle 5.3.2+
(`MOODLE_503_STABLE`, version string `2026100502.02`) under moodlehq/moodle-docker, with the
tool on this repository's commit at the time. Both a student and a teacher launch reached an
authenticated session. The sections below are what happened, not what should happen; where an
earlier draft of this file was wrong,
[What the first run corrected](#what-the-first-run-corrected) says so.

Everything here is scripted in [`tools/moodle/`](../tools/moodle/), including a driver that
prints every hop of the launch.

## Why there is no `moodle` service in docker-compose.yml

The obvious move is a `moodle` service behind a compose profile. The usual image for that,
`bitnami/moodle`, stopped receiving updates in 2025 and the old builds were moved to an
unmaintained `bitnamilegacy` namespace, which receives no security patches. Shipping that in
a repository's compose file makes it the default thing people run, and defaults outlive the
comment that excused them.

Moodle HQ publishes its own development environment,
[moodlehq/moodle-docker](https://github.com/moodlehq/moodle-docker), which is maintained and
is what Moodle's own CI uses. It lives in its own repository and points at a Moodle source
checkout, so it is a thing you run *beside* this project rather than inside it.

## 1. Run Moodle

```bash
git clone --depth 1 --branch MOODLE_503_STABLE \
    https://github.com/moodle/moodle.git /path/to/moodle
git clone --depth 1 https://github.com/moodlehq/moodle-docker.git
cd moodle-docker

export MOODLE_DOCKER_WWWROOT=/path/to/moodle
export MOODLE_DOCKER_DB=pgsql
export MOODLE_DOCKER_WEB_PORT=8080      # not 8000: this project's backend is on 8000
export MOODLE_DOCKER_PHP_VERSION=8.3

cp config.docker-template.php "$MOODLE_DOCKER_WWWROOT/config.php"
bin/moodle-docker-compose up -d
bin/moodle-docker-wait-for-db
bin/moodle-docker-compose exec webserver php admin/cli/install_database.php \
    --agree-license --fullname=ChemFluxTest --shortname=cfx \
    --adminuser=admin --adminpass='Password1!' --adminemail=admin@example.com
```

Moodle is then on `http://localhost:8080`, and `$CFG->wwwroot` — which is the `iss` of every
token it signs — is exactly that string.

Three things that cost time on the first run:

- **`config.php` goes at the root of the Moodle checkout, not in `public/`.** Moodle 5 moved
  the web root to `public/`, and `public/config.php` already exists as a shipped loader that
  reads `../config.php`. Overwriting it does not help, and the CLI installer looks only at
  the root, where it reports `config.php does not exist, can not continue` and nothing else.
  Check with `ls` before blaming the installer; an unset `$MOODLE_DOCKER_WWWROOT` in the
  shell that ran `cp` is the likely cause, since `cp` then writes to `/config.php`.
- **`admin/cli` also stays at the root** in the `public/` layout, so the install command
  above runs from `/var/www/html`, not `/var/www/html/public`. The web server finds the new
  layout by itself: `moodlehq/moodle-php-apache` logs `Detected /public directory`.
- **Under WSL, the containers die between commands** if nothing is holding the distro open:
  WSL shuts the distro down when the last session exits, taking `dockerd` with it. Keep a
  session alive (`wsl -d Ubuntu -- bash -lc 'sleep 10800'` in the background is enough) for
  as long as the Moodle stack needs to live.

> **LTI 1.3 needs a working `openssl.cnf` on the Moodle container.** Moodle's own tracker
> records this as a prerequisite. `moodlehq/moodle-php-apache` has one; if you build your own
> image and key generation fails on the Moodle side, that is the first thing to check.

## 2. Register this tool *in* Moodle

Doing it by hand means **Site administration → Plugins → Activity modules → External tool →
Manage tools → configure a tool manually**, then creating a course, two users and an activity.
[`tools/moodle/setup_lti.php`](../tools/moodle/setup_lti.php) does all of it in one command
and prints what the other half needs:

```bash
cp /path/to/ChemFlux-X/tools/moodle/setup_lti.php "$MOODLE_DOCKER_WWWROOT/"
bin/moodle-docker-compose exec webserver php setup_lti.php --toolbase=http://localhost:5173
```

It creates the LTI 1.3 tool type, a course `chemflux`, `teacher1` and `student1` (password
`Password1!`), and an External tool activity, then prints the issuer, client ID, deployment
ID and the `register_platform` command to paste. Re-running it deletes and recreates the tool
type, so the client ID changes; re-register when it does.

The values it sets, if you are doing this through the UI instead:

| Field | Value |
|---|---|
| Tool name | ChemFlux-X |
| Tool URL | `http://localhost:5173/` |
| LTI version | **LTI 1.3** |
| Public key type | RSA key (see §6; Keyset URL anywhere Moodle can reach the tool) |
| Public key | the contents of `lti-public-key.pem` |
| Initiate login URL | `http://localhost:5173/api/lti/login` |
| Redirection URI(s) | `http://localhost:5173/api/lti/launch` |
| Privacy: share name / email | Always |
| Services → IMS LTI Assignment and Grade Services | Use for grade sync and column management |

Two things to get right:

- **The host is `localhost`, not `host.docker.internal`.** During a launch Moodle never calls
  this tool from inside its container: every hop is a redirect or a form POST that the
  *browser* makes, so the only thing that has to resolve is what the browser sees. Verified
  by the run above, where a containerised Moodle and a tool on the Docker host talked to each
  other through `localhost` with no `host.docker.internal` anywhere.
  This changes when AGS lands: a grade passback is the tool calling Moodle server-side, and
  That changed with grade passback, which *is* the tool calling Moodle server-side and
  Moodle checking the tool's signature. The tool reaching Moodle at `localhost:8080` is fine.
  Moodle reaching the tool is not, and §6 is about what to do instead.
- **Public key type.** This is where Moodle looks for *our* signing key. The launch half does
  not need it — we verify Moodle's signature, not the other way round, and the first run here
  launched fine with the keyset URL pointing at an endpoint that did not exist yet. Grade
  passback does need it, and §6 covers which of the two settings to use.

Whatever host you use must also be what `CHEMFLUX_TOOL_BASE_URL` is set to, and it must match
the registered redirect URI exactly, scheme and port included. Moodle checks the incoming
`redirect_uri` against its stored list and, on a mismatch, throws a bare `Invalid request`
from `mod/lti/auth.php` that names nothing.

## 3. Register Moodle *in* this tool

```bash
cd backend
uv run python -m app.register_platform \
    --issuer http://localhost:8080 \
    --client-id <the client ID setup_lti.php printed> \
    --deployment-id <the deployment ID setup_lti.php printed>
```

The three endpoint URLs are derived from the issuer on Moodle's standard paths
(`/mod/lti/auth.php`, `/mod/lti/token.php`, `/mod/lti/certs.php`). Pass `--auth-login-url`,
`--auth-token-url` and `--jwks-url` for any other VLE.

**The issuer must be exactly the `iss` Moodle puts in its tokens**, which is `$CFG->wwwroot`.
A trailing slash is stripped, but `http` vs `https` and the port are not negotiable: the
lookup is an exact match, and a mismatch produces `No platform is registered for issuer`.
Moodle's deployment ID is the tool type's row id, so it is usually just `1`.

Check it, and see everything registered:

```bash
uv run python -m app.register_platform --list
```

## 4. Run this tool so the browser can reach it

```bash
cd backend
CHEMFLUX_TOOL_BASE_URL=http://localhost:5173 \
CHEMFLUX_DEV_LOGIN=false \
CHEMFLUX_SESSION_SECRET=$(python -c "import secrets; print(secrets.token_urlsafe(32))") \
CHEMFLUX_CORS_ORIGINS='["http://localhost:5173","http://localhost:8080"]' \
uv run uvicorn app.main:app --host 127.0.0.1 --port 8000

cd frontend && npm run dev    # :5173, proxies /api through to :8000
```

`CHEMFLUX_TOOL_BASE_URL` is the Vite port, not uvicorn's: the browser only ever talks to
:5173. `dev_login` is off by default, which is what you want here and is why the line above
spells it out rather than relying on it — a stray `backend/.env` from ordinary development
turns it back on. With it on, every request is an instructor whether the
launch worked or not, so you cannot tell a working launch from a broken one — which is the
whole point of the exercise.

## 5. Launch

In a browser: open `http://localhost:8080`, log in as `student1` or `teacher1`
(`Password1!`), open the course and the activity. The app appears in Moodle's iframe with the
launched user's name in the top bar; a teacher sees **Author**, a student does not, and
`#/author` tells a student that authoring is for instructors.

Scripted, which is what the run above did:

```bash
cd backend
uv run python ../tools/moodle/drive_launch.py --user student1 --cmid 2
uv run python ../tools/moodle/drive_launch.py --user teacher1 --cmid 2
```

`drive_launch.py` follows every hop by hand and prints each one, then prints the claims
Moodle actually sent and probes the instructor gate. It ends `LAUNCH OK`. What it cannot
check is anything a browser decides, so there is a second script for that:

```bash
uv run --with playwright python ../tools/moodle/browser_launch.py --user student1 --cmid 2
```

That one drives real Chrome through the same launch and reports which cookies Chrome kept and
what `/api/me` returns from inside the Moodle iframe.

## 6. Grade passback

A launch and a grade passback go opposite ways, and the second needs three things the first
does not.

**A signing key for this tool.** Asking Moodle for an access token means sending a JWT signed
by us, which Moodle checks against the public key it holds. Generate a pair and point the
backend at the private half:

```bash
cd backend
openssl genpkey -algorithm RSA -pkeyopt rsa_keygen_bits:2048 -out lti-private-key.pem
openssl pkey -in lti-private-key.pem -pubout -out lti-public-key.pem
CHEMFLUX_LTI_PRIVATE_KEY_FILE=lti-private-key.pem ... uv run uvicorn app.main:app ...
```

`*.pem` is git-ignored. With no key configured the tool posts nothing and says so in the
attempt it returns; the attempt itself is saved either way.

`GET /api/lti/jwks` then serves the public half as a JWKS, which is what a platform fetches
when it is configured with a keyset URL:

```json
{"keys": [{"kty": "RSA", "kid": "ddfb921e…", "alg": "RS256", "use": "sig", "n": "…", "e": "AQAB"}]}
```

**A way for Moodle to get that key.** This is where a local stack differs from a real one.
The Moodle container cannot reach a server on the Docker host: `host.docker.internal`,
`172.17.0.1` and `host-gateway` all time out from inside the webserver container here, and
WSL's own gateway cannot reach a Windows-side server bound to `127.0.0.1` either. A keyset
URL of `http://localhost:5173/api/lti/jwks` therefore resolves to the container itself and
fetches nothing. Moodle's other option is to hold the key directly, so `setup_lti.php` takes
the public key as a file:

```bash
cp /path/to/ChemFlux-X/backend/lti-public-key.pem "$MOODLE_DOCKER_WWWROOT/"
bin/moodle-docker-compose exec webserver php setup_lti.php \
    --toolbase=http://localhost:5173 \
    --publickeyfile=/var/www/html/lti-public-key.pem
```

Without `--publickeyfile` the script configures the keyset URL, which is the right setting
for a deployment where the platform really can reach the tool.

**Grades switched on, in two places.** Moodle sends the AGS endpoint claim only when both
are set, and neither implies the other:

| Where | Setting |
|---|---|
| Tool type | `ltiservice_gradesynchronization = 2` — *Use this service for grade sync and column management* |
| Activity | `instructorchoiceacceptgrades = 1` and a non-zero maximum grade |

`setup_lti.php` sets both. The first run of this slice had the activity right and the service
off, and the launch carried no `lti-ags/claim/endpoint` at all — no error anywhere, just a
missing claim. `drive_launch.py` now prints the claim, and says so when it is absent.

### Running it

```bash
cd backend
uv run python ../tools/moodle/drive_launch.py --user student1 --cmid 2 \
    --structure "COc1ccc(cc1)C(C)=O"
```

Step 10 submits that answer and reports what came back:

```
[8] What Moodle actually claimed
    endpoint: {"scope": ["…/lineitem", "…/lineitem.readonly", "…/result.readonly",
               "…/score"], "lineitems": "http://localhost:8080/mod/lti/services.php/2/lineitems…"}

[10] Grade passback: submit an attempt and see if the score reaches Moodle
    POST attempt on question 1: 200
    score 1.0  grade_reported: yes, the platform accepted it
```

And in Moodle's gradebook:

```
student1  ChemFlux-X activity  final=100.00000 / 100.00000
```

Submitting a wrong answer afterwards moved it to `0.00000 / 100.00000`, so the value
transfers rather than just the fact of a post.

### What this run corrected

- **An instructor's score is refused, and that is correct.** Moodle answers `400` with an
  empty body to a score for anyone who is not a graded participant, so a teacher trying a
  question produced `grade_reported: false` — which would have told them their mark went
  missing when nothing of the sort happened. The tool now skips passback for staff and
  reports "no gradebook to post to" instead.
- **`lti_grade_item_update()` lives in `mod/lti/lib.php`**, not `locallib.php`. Requiring
  only the latter gives `Call to undefined function` at the point an existing activity is
  switched to accepting grades.
- **Turning grades on for an activity that already exists needs the grade item creating too.**
  Setting the two columns on the `lti` row leaves no gradebook column to write into.

## 7. Deep linking

Deep linking runs once, when a teacher adds the activity. Moodle sends an
`LtiDeepLinkingRequest` instead of a resource link request, the tool shows a picker, and the
browser posts a signed response back. From then on every ordinary launch of that activity
carries the chosen question as a custom parameter.

It needs `lti_contentitem = 1` on the tool type, which `setup_lti.php` sets, and the same
signing key as grade passback (§6) -- the response is a JWT the tool signs.

### The protocol, with httpx

```bash
cd backend
uv run python ../tools/moodle/drive_deeplink.py --typeid 8 --question 1
```

```
[3] Through the OIDC hops to the tool
    message_type: LtiDeepLinkingRequest
    deep_link_return_url: http://localhost:8080/mod/lti/contentitem_return.php?course=2&id=8&sesskey=…
    accept_types: ['ltiResourceLink']
    accept_multiple: True
    303 -> http://localhost:5173/#/deeplink

[4] Choosing question 1
    content_items: [{"type": "ltiResourceLink", "url": "http://localhost:5173",
                     "title": "Unknown A: C9H10O2", "custom": {"question_id": "1"},
                     "lineItem": {"scoreMaximum": 100, "label": "Unknown A: C9H10O2"}}]

[5] Posting the signed response back to Moodle
    200
    in Moodle's return page: question_id=1
```

Moodle's return page carries the settings it will write into the activity, which is the
clearest confirmation that it understood the response:

```
{"name":"Unknown A: C9H10O2", "toolurl":"http://localhost:5173", "instructorchoiceacceptgrades":1,
 "grade_modgrade_point":100, "instructorcustomparameters":"question_id=1",
 "selectcontentindicator":"Content selected"}
```

The `lineItem` in the content item is why `instructorchoiceacceptgrades` comes back as 1:
asking for a gradebook column at deep-link time is what stops an activity being created with
grades off, which would make §6 impossible for it.

### The picker, in a real browser

```bash
uv run --with playwright python ../tools/moodle/browser_deeplink.py --typeid 8 \
    --question "Unknown A"
```

```
[3] What the instructor is offered
    - The whole question list
    - Unknown A: C9H10O2
[5] What Moodle said
    Successfully fetched tool configuration from the selected content.
    instructorcustomparameters it will write: 'question_id=1'
```

### The other half: launching what was picked

```bash
uv run python ../tools/moodle/drive_launch.py --user student1 --cmid 2
```

```
[6] POSTing the launch to the tool
    303
    redirect to: http://localhost:5173/#/1

[8] What Moodle actually claimed
    custom: {"question_id": "1"}
```

### What was not driven, and why

**The teacher's final "Save".** Moodle 5 renders the activity settings form with JavaScript,
and `course/modedit.php?add=lti` now answers "The manual creation of tools without a course
tool definition is no longer supported", so neither httpx nor a scripted form POST can
complete it. The run above instead wrote the `instructorcustomparameters` value that Moodle's
own return page said it would write, and launched the real activity with it. Everything
either side of that one click is driven against Moodle; the click itself is not.

### What this run corrected

- **`lti_contentitem` is a separate setting from the grade service.** Without it Moodle
  offers no content selection at all and never sends an `LtiDeepLinkingRequest`.
- **The picker must be an instructor-only screen in the tool, not just in the platform.**
  Moodle is not required to have checked, and a student who reached it would be handed every
  question plus a way to sign a response as this tool. The launch refuses with 403 and the
  frontend treats `#/deeplink` as an authoring route.
- **The return URL has to come from the session, not the request.** It arrives in a launch
  the platform signed and is kept in the cookie this tool signs. Taking it from a form field
  would let anyone holding a session point a signed response wherever they liked.
- **A stale Vite dev server will serve a half-updated module.** The picker rendered nothing
  for one run because the served transform of `App.tsx` had the new import but not the new
  JSX. Restarting Vite fixed it; nothing was wrong with the code.

## What a real launch contains

The claims Moodle 5.3 sent, trimmed to what this tool reads:

```
iss             "http://localhost:8080"
aud             "<client id>"
sub             "4"
name            "Sam Student"
email           "student1@example.org"
version         "1.3.0"
message_type    "LtiResourceLinkRequest"
deployment_id   "1"
target_link_uri "http://localhost:5173/"
roles           ["http://purl.imsglobal.org/vocab/lis/v2/membership#Learner"]
context         {"id": "2", "label": "chemflux", "title": "Organic Spectroscopy",
                 "type": ["CourseSection"]}
resource_link   {"id": "1", "title": "ChemFlux-X activity", "description": ""}
```

A teacher's differs only in `sub`, `name`, `email` and
`roles: ["http://purl.imsglobal.org/vocab/lis/v2/membership#Instructor"]`.

The role vocabulary is `http://`, not `https://`, even though the claim *names* are
`https://`. `app/lti/claims.py` lists both spellings in `STAFF_ROLES`; the `http://` ones are
what Moodle actually sends.

The gate behaved as designed: `POST /api/questions` as the student returned
`403 Only instructors can author questions.`, and as the teacher got past the gate (422 on a
deliberately incomplete body, so nothing was created).

## What the first run corrected

Four things an earlier draft of this file got wrong, kept here because they are the kind of
thing a careful reading of the documentation produces and only a run can disprove:

1. **`host.docker.internal` was not needed, and naming it was wrong.** The claim behind it —
   that Moodle must reach the tool from inside its container — is false for a launch. Every
   hop is browser-mediated.
2. **Moodle's default port collided with ours.** The draft said Moodle is on `:8000` *and*
   told you to run uvicorn on `:8000`. Hence `MOODLE_DOCKER_WEB_PORT=8080`.
3. **The session cookie survives.** The draft warned that `SameSite=None; Secure` would be
   dropped over plain `http`, and called it the thing most likely to bite. Chrome kept it:
   `localhost` is a trustworthy origin, so a `Secure` cookie set over `http://localhost` is
   accepted, including by a cross-site iframe. Verified with real Chrome, in Moodle's iframe,
   with `/api/me` returning 200 from inside it. The warning still holds for any host that is
   not `localhost` — serve both over https there.
4. **It sent you to an admin screen for the client ID and deployment ID.** Moodle does show
   them there, but copying two generated strings out of a web page into a terminal is the
   step most likely to go wrong silently, so `setup_lti.php` prints the whole
   `register_platform` command instead.

Re-running `setup_lti.php` deletes and recreates the tool type, so Moodle mints a new
client ID. That is a different platform registration as far as this tool is concerned, and
local users are keyed on (registration, `sub`), so every user comes back as a *new* local
user with no history — `teacher1` was `user_id` 3 before a re-run and 5 after. Expected given
the key, but worth knowing before you re-run it against anything you care about.

One cosmetic problem the run did find and nobody has fixed: inside Moodle's embed container
the iframe is short, and Ketcher and NMRium both throw `negative value is not valid` SVG
errors as they lay out into it. The app is usable; the editors are cramped.

## When it does not work

| Symptom | Likely cause |
|---|---|
| `config.php does not exist, can not continue` | It is not at the root of the Moodle checkout. `public/config.php` is a different file and is not the one to create. |
| Containers were up a minute ago and are gone | WSL shut the distro down. Hold a session open. |
| `No platform is registered for issuer ...` | The `--issuer` does not match `$CFG->wwwroot` exactly. The message names what it received; compare them character by character. |
| `Deployment ... is not registered for this platform` | Re-run the registration with `--deployment-id`. It is Moodle's tool type id. |
| `Invalid request` from `mod/lti/auth.php`, with nothing else | The `redirect_uri` is not in Moodle's stored list for that tool, or `lti_message_hint` did not survive the trip. If you wrote the client yourself, unescape the HTML entities in Moodle's hidden form fields before posting them — a browser does, and Moodle `json_decode`s the result. |
| `The launch token did not verify` | Moodle could not be reached at its `jwks_url`, or its key rotated and the fetch failed. Check the URL in `--list`. |
| `This launch has expired or has already been used` | A reload of the launch POST. Open the activity again rather than refreshing — one state, one launch, by design. |
| The app loads but is signed out | The session cookie is `SameSite=None; Secure`. On `localhost` a browser keeps it; anywhere else over plain `http` it will not. Serve both over https. |
| Everyone is an instructor | `CHEMFLUX_DEV_LOGIN` is on, most likely from a `backend/.env` left over from ordinary development. It is off by default. |
| A teacher's launch ends up at Moodle's `editmode.php` | A scripted client picking "the first form on the page". The teacher's activity page carries Moodle's edit-mode form first; match on the form that has `lti_message_hint`. |
