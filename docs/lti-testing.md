# Testing a launch against a real Moodle

The LTI code has thorough tests, but they are tests against a platform *this repository
invented*: `tests/integration/test_lti_launch.py` generates an RSA key, serves it as a JWKS
and mints its own tokens. A fake platform agrees with our reading of the specification by
construction, so it cannot find the places where that reading is wrong. Real Moodle can.

This is the procedure for doing that. **It has not been executed by whoever wrote this file**
— there is no Docker on that machine — so treat it as a careful reading of the Moodle
documentation rather than a transcript. Corrections welcome; it is a short document precisely
so that fixing it is cheap.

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

Follow moodle-docker's own README. In outline:

```bash
git clone https://github.com/moodlehq/moodle.git /path/to/moodle
git clone https://github.com/moodlehq/moodle-docker.git
cd moodle-docker
export MOODLE_DOCKER_WWWROOT=/path/to/moodle
export MOODLE_DOCKER_DB=pgsql
cp config.docker-template.php $MOODLE_DOCKER_WWWROOT/config.php
bin/moodle-docker-compose up -d
bin/moodle-docker-wait-for-db
bin/moodle-docker-compose exec webserver php admin/cli/install_database.php \
    --agree-license --fullname="Dev" --shortname="dev" --adminpass="Password1!"
```

Moodle is then on `http://localhost:8000` by default.

> **LTI 1.3 needs a working `openssl.cnf` on the Moodle container.** Moodle's own tracker
> records this as a prerequisite; if key generation fails on the Moodle side, that is the
> first thing to check.

## 2. Register this tool *in* Moodle

**Site administration → Plugins → Activity modules → External tool → Manage tools →
configure a tool manually.**

| Field | Value |
|---|---|
| Tool name | ChemFlux-X |
| Tool URL | `http://host.docker.internal:5173/` |
| LTI version | **LTI 1.3** |
| Public key type | Keyset URL — but see below |
| Initiate login URL | `http://host.docker.internal:5173/api/lti/login` |
| Redirection URI(s) | `http://host.docker.internal:5173/api/lti/launch` |

Two things to get right:

- **The host.** Moodle is in a container and must reach this tool at an address that resolves
  *from inside that container*, which is not `localhost`. `host.docker.internal` works on
  Docker Desktop. Whatever you use must also be what `CHEMFLUX_TOOL_BASE_URL` is set to, and
  it must match the registered redirect URI exactly, scheme and port included.
- **Public key type.** This is where Moodle will look for *our* signing keys. The launch half
  does not need them — we verify Moodle's signature, not the other way round — but Moodle's
  form asks anyway. Until the tool keypair lands with AGS, use RSA key and paste anything
  Moodle accepts, or point the keyset URL at an endpoint that does not exist yet and ignore
  the resulting service failures. **Grade passback will not work either way**; that is the
  next slice, not a misconfiguration.

Save the tool, then open its details. Moodle shows the **client ID** and the **deployment
ID**. You need both.

## 3. Register Moodle *in* this tool

```bash
cd backend
uv run python -m app.register_platform \
    --issuer http://localhost:8000 \
    --client-id <the client ID Moodle showed> \
    --deployment-id <the deployment ID Moodle showed>
```

The three endpoint URLs are derived from the issuer on Moodle's standard paths
(`/mod/lti/auth.php`, `/mod/lti/token.php`, `/mod/lti/certs.php`). Pass `--auth-login-url`,
`--auth-token-url` and `--jwks-url` for any other VLE.

**The issuer must be exactly the `iss` Moodle puts in its tokens**, which is its configured
site URL. A trailing slash is stripped, but `http` vs `https` and the port are not negotiable:
the lookup is an exact match, and a mismatch produces `No platform is registered for issuer`.

Check it, and see everything registered:

```bash
uv run python -m app.register_platform --list
```

## 4. Run this tool so Moodle can reach it

```bash
CHEMFLUX_TOOL_BASE_URL=http://host.docker.internal:5173 \
CHEMFLUX_DEV_LOGIN=false \
CHEMFLUX_SESSION_SECRET=$(python -c "import secrets; print(secrets.token_urlsafe(32))") \
uv run uvicorn app.main:app --host 0.0.0.0 --port 8000
```

Turn `dev_login` off for this. With it on, every request is an instructor whether the launch
worked or not, so you cannot tell a working launch from a broken one — which is the whole
point of the exercise.

## 5. Launch

Add an External tool activity to a course, pick ChemFlux-X, and open it as a student and then
as a teacher.

What should happen: the activity opens the app in an iframe; a teacher sees **Author** in the
top bar; a student does not, and `#/author` tells them authoring is for instructors.

## When it does not work

| Symptom | Likely cause |
|---|---|
| `No platform is registered for issuer ...` | The `--issuer` does not match Moodle's site URL exactly. The message names what it received; compare them character by character. |
| `Deployment ... is not registered for this platform` | Re-run the registration with `--deployment-id`. |
| `The launch token did not verify` | Moodle could not be reached at its `jwks_url`, or its key rotated and the fetch failed. Check the URL in `--list`. |
| `This launch has expired or has already been used` | A reload of the launch POST. Open the activity again rather than refreshing — one state, one launch, by design. |
| The app loads but is signed out | The session cookie is `SameSite=None; Secure`, which a browser will drop over plain `http` on anything but `localhost`. Serve both over https, or expect this. |
| Everyone is an instructor | `CHEMFLUX_DEV_LOGIN` is still on. |

That last cookie row is the one most likely to bite, and it is the main thing worth confirming
against a real browser rather than a test client, because `TestClient` does not enforce it.
