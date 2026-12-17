# Moodle verification scripts

Five scripts for checking an LTI 1.3 launch against a real Moodle rather than against the
fake platform in `backend/tests/integration/test_lti_launch.py`. They are not part of the
package, have no tests of their own (they need a live Moodle), and are not run by CI beyond
a lint pass. The full procedure, with what each step is for and what went wrong the first
time, is in [`docs/lti-testing.md`](../../docs/lti-testing.md).

| Script | Runs where | Does |
|---|---|---|
| `setup_lti.php` | inside the Moodle container | Creates the tool type, a course, `teacher1` and `student1`, and an External tool activity with grades on. Prints the issuer, client ID, deployment ID and the `register_platform` command. |
| `drive_launch.py` | on your machine | Walks the whole launch with `httpx`, printing every hop, the claims Moodle sent, what the instructor gate did, and whether a submitted score reached the gradebook. |
| `browser_launch.py` | on your machine | Does the same in real Chrome, and reports the cookies Chrome kept and what `/api/me` returns from inside Moodle's iframe. |
| `drive_deeplink.py` | on your machine | Walks a deep linking round trip: Moodle's request, the picker, the signed response, and what Moodle made of it. |
| `browser_deeplink.py` | on your machine | Opens the picker in real Chrome, clicks a question, and reports the settings Moodle will write into the activity. |

```bash
# in moodle-docker, with MOODLE_DOCKER_WWWROOT set.
# --publickeyfile is for a containerised Moodle, which cannot fetch the tool's keyset from
# the Docker host; without it the tool type gets a keyset URL instead.
cp /path/to/ChemFlux-X/tools/moodle/setup_lti.php "$MOODLE_DOCKER_WWWROOT/"
cp /path/to/ChemFlux-X/backend/lti-public-key.pem "$MOODLE_DOCKER_WWWROOT/"
bin/moodle-docker-compose exec webserver php setup_lti.php \
    --toolbase=http://localhost:5173 --publickeyfile=/var/www/html/lti-public-key.pem

# in ChemFlux-X/backend, after registering what that printed
uv run python ../tools/moodle/drive_launch.py --user student1 --cmid 2 \
    --structure "COc1ccc(cc1)C(C)=O"
uv run python ../tools/moodle/drive_launch.py --user teacher1 --cmid 2
uv run --with playwright python ../tools/moodle/browser_launch.py --user student1 --cmid 2
```

```bash
# deep linking, with the tool type id setup_lti.php printed
uv run python ../tools/moodle/drive_deeplink.py --typeid 8 --question 1
uv run --with playwright python ../tools/moodle/browser_deeplink.py --typeid 8 \
    --question "Unknown A"
```

`drive_launch.py` and `drive_deeplink.py` end `LAUNCH OK` / `DEEP LINK OK`. The two browser
scripts exit 0 when the thing only a browser can decide worked, and write
`browser_launch.png` and `browser_deeplink.png` where they are run; both are git-ignored.

The passwords and usernames here are fixtures for a throwaway local Moodle. Nothing in this
directory should ever point at a Moodle anyone else uses.
