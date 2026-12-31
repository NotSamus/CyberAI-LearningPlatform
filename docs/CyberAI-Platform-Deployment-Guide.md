# CyberAI Learning Platform: deployment guide

As of December 18, 2026. The project is `~/Desktop/CyberAI-LearningPlatform` (git, on GitHub). The same
material, styled, is in the project's `Server guide.pdf` (built from `docs/server_guide.tex`).

## In short

There are two ways to run the platform:

| | `./dev.sh --lan` | Docker stack (`deploy/docker-compose.yml`) |
| --- | --- | --- |
| Meant for | Trying it with people you trust, test accounts only | A class |
| What the UTEP servers run today | **yes** | not yet |
| Address | `http://<server address>:3000`; site and notebooks share one address | Two names under one parent domain, HTTPS from Caddy |
| Secrets | New on every start | Kept in `deploy/.env` |
| Migrations | Applied at every start | Run by hand after every update |
| Stops | Ctrl+C in its terminal (student notebooks too) | Stays up; `docker compose down` stops it |

Either way, database contents and students' files survive a stop: they live in Docker volumes. Running
`./backup.sh schedule` once backs both up every night (see Backups).

## What runs

| Service | What it does | Reaches |
| --- | --- | --- |
| Caddy | HTTPS; `/api` and `/oauth` to the backend, the rest to the frontend, the hub's name to JupyterHub. Only service with published ports (80, 443) | frontend, backend, hub |
| Frontend | Next.js pages; holds no data | - |
| Backend | FastAPI: accounts, lessons, assignments, grades. Only service on the database network | Postgres, hub API, grader |
| Postgres 16 | Everything the class makes | - |
| JupyterHub | One JupyterLab container per person (stops after 30 idle min or 4 h); has the Docker socket | students' notebooks |
| Grader | Otter-Grader in a throwaway container per submission (no network, 2 GB, 1 CPU, 5 min); has the Docker socket, no database | grading jobs |

---

## Option A: `./dev.sh --lan` (what the UTEP servers run today)

### Before the first start

On the server: Docker, Node, conda, and the project cloned.

```bash
conda activate CyberP          # the environment's name differs per server (cyberp312 on trucyber8)
pip install -r api/requirements.txt
(cd frontend && npm install)
```

### Start it

```bash
./dev.sh --lan
```

- The first start builds the notebook image (slow). Later starts apply the migrations and rebuild the grader by themselves.
- Open the address it prints (`==> Open http://...`), **on the server too**: logging in at `localhost` is refused in this mode.
- Wrong address picked? `DEV_HOST=10.0.0.5 ./dev.sh --lan`. Port 3000 taken? `FRONTEND_PORT=3001 ./dev.sh --lan`.
- Run it with the conda environment active, not `(base)`: otherwise the backend never starts and every page shows `ECONNREFUSED` for `/api`.

| Piece | Port | Notes |
| --- | --- | --- |
| Site | 3000 | `FRONTEND_PORT` |
| Backend | 8003 | moves to the next free port by itself |
| JupyterHub | 8081 | browsers load notebooks from here: must be reachable too |
| Postgres | 5433 | this machine only |
| Grader | 8090 | this machine only |

### The first admin

In a second terminal, while `dev.sh` runs:

```bash
cd api
python -m app.manage create-user admin --role teacher --admin    # asks for the password twice
```

Then log in as that admin and add everyone else under **Admin > Accounts** (the password is shown once).

### When the firewall lets only SSH through

If port 3000 on the server times out from other computers, run the tunnel **from your own computer**. It
starts `./dev.sh --lan` on the server over SSH and forwards 3000 and 8081; people on your network open
`http://<your computer's address>:3000`.

```bash
# stop any ./dev.sh already running on the server first
./dev-tunnel.sh iqsec.cs.utep.edu
# another folder or conda environment on the server (defaults shown)
REMOTE_DIR=CyberAI-LearningPlatform CONDA_ENV=llm ./dev-tunnel.sh <server>
```

Your computer has to stay on, awake and connected; its address changes with the network, so run it again after moving.

### Which server (as of December 14, 2026; firewalls change, so test first)

| Server | From outside | How to run |
| --- | --- | --- |
| `trucyber8.cs.utep.edu` | site (3000) and backend (8003) answer; traffic Docker forwards into containers is dropped (ufw is off), so the hub's 8081 needs `dev.sh`'s relay | `./dev.sh --lan` on the server; check 8081 answers from outside. Project `~/CyberAI-LearningPlatform`, env `cyberp312` |
| `iqsec.cs.utep.edu`, `jakar.utep.edu`, `punakha.utep.edu` | only SSH | `./dev-tunnel.sh <server>` from your computer |

### Why this is not for a class

- Plain `http`: passwords cross the network unencrypted. Use test accounts.
- The site and the notebooks share one address, so a notebook server receives the visitor's platform login;
  someone with a notebook could act as a teacher who opens their notebook server.
- The Docker stack (option B) gives them separate names and HTTPS, which prevents both.

---

## Option B: the Docker stack (for a class)

### What it needs

- Ubuntu (the setup script is written for 24.04), a user with `sudo`.
- Two DNS names under **one parent domain** pointing at the server, e.g. `app.<domain>` and `hub.<domain>`.
- Ports 80 and 443 reachable from where students are.

### 1. Prepare the server

```bash
git clone <the repository> && cd CyberAI-LearningPlatform
bash deploy/scripts/host-setup.sh
```

It installs the NVIDIA driver (reboot, then run it again; it is safe to rerun), Docker with compose, the
NVIDIA Container Toolkit; opens only SSH, 80 and 443 in `ufw`; and blocks students' containers from the
school network (10/8, 192.168/16) and cloud metadata (169.254/16). It assumes a GPU: on a server without
one, install Docker and add the firewall rules by hand.

### 2. Make `deploy/.env`

```bash
cd deploy
bash scripts/make-env.sh       # copies .env.example, generates every empty or "change-me" secret, keeps the rest
nano .env                      # set APP_DOMAIN, HUB_DOMAIN, APP_ORIGIN, HUB_ORIGIN
```

| Setting | Default | What it is |
| --- | --- | --- |
| `APP_DOMAIN`, `HUB_DOMAIN` | - | The site's and the notebooks' names, same parent domain |
| `APP_ORIGIN` | - | **Exactly** what people type, `https://`, no path. Anything else: every login refused |
| `HUB_ORIGIN` | - | The notebooks' address; built into the frontend (rebuild after changing it) |
| `OAUTH_CLIENT_SECRET` | secret | The hub's login through the platform |
| `PLATFORM_HUB_API_TOKEN` | secret | The backend's key to the hub's API |
| `JUPYTERHUB_CRYPT_KEY` | secret | Never change on a running server |
| `POSTGRES_PASSWORD` | secret | Never change on a running server |
| `GRADER_TOKEN` | secret | The backend's key to the grader |
| `GPU_NOTEBOOKS` | `off` | `on` turns GPU notebooks back on for everyone |
| `GPU_IDS`, `MAX_SESSIONS_PER_GPU` | `0`, `4` | Which GPUs; servers sharing one |
| `CPU_IMAGE`, `GPU_IMAGE` | `cyberai/notebook-cpu:latest`, `cyberai/notebook-gpu:latest` | Notebook and grading images |
| `CPU_PROFILE_CPUS`, `CPU_PROFILE_MEM` | `1`, `2G` | Cap per CPU notebook server |
| `GPU_PROFILE_CPUS`, `GPU_PROFILE_MEM` | `4`, `12G` | Cap per GPU notebook server |
| `GRADER_MEMORY`, `GRADER_TIMEOUT`, `GRADER_PARALLEL` | `2g`, `300`, `2` | Per grading job; jobs at once |

The backend refuses a secret shorter than 32 characters, containing `dev-`, or still `change-me`. Never
commit `deploy/.env`.

### 3. Build the notebook images

`docker compose` does not build these; grading jobs run in them too.

```bash
(cd images && docker build --network=host -f cpu/Dockerfile -t cyberai/notebook-cpu . \
           && docker build --network=host -f gpu/Dockerfile -t cyberai/notebook-gpu .)
```

`--network=host` makes the build use the server's own DNS; without it, a university firewall stops it with
"Failed to resolve 'pypi.org'".

### 4. Start, create the tables, make the first admin

```bash
docker compose up -d --build
docker compose exec backend alembic -c ../sql/alembic.ini upgrade head
docker compose exec backend python -m app.manage create-user admin --role teacher --admin
```

The server's database starts empty: accounts from a laptop are not copied. Give this admin a long password of its own.

### 5. Check that it works

1. `docker compose ps`: six services up.
2. Open `APP_ORIGIN`, log in as the admin. If every login is refused, `APP_ORIGIN` is not exactly that address.
3. **Admin > Accounts**: add a test student. **Admin > JupyterHub** should show the hub's panel.
4. **Teach > Assignments > Upload notebook**: upload `assignments/otter-example/functions.ipynb` from the
   project (it is autograded, so this also proves the grader works). Give it to the test student, publish.
5. Log in as the test student in a private window, open it, press **Submit**: a score should appear within a minute.
6. Log out, then remove the test account.

### Behind a university proxy

- Every visitor then arrives from the proxy's address and shares one lockout counter (5 wrong passwords,
  15 minutes): add `trusted_proxies` with **exactly** the proxy's address to `deploy/Caddyfile`, nothing wider.
- The proxy must let large requests through (61 MB notebook with data files; 101 MB lessons import to
  `/api/teach/lesson-imports`) and wait several minutes for an import to answer.
- Keep the backend reachable only through Caddy (it has no published port): it trusts `X-Forwarded-For`.

---

## Updating

Docker stack, from `deploy/`:

```bash
git pull
docker compose up -d --build                                             # rebuilds what changed
docker compose exec backend alembic -c ../sql/alembic.ini upgrade head   # every time; harmless when nothing is new
```

- Until the migrations run, pages that need a new table answer with an error.
- When `deploy/images/` changed, rebuild the notebook images (step 3). Running notebook servers keep the old
  image until they restart.
- After changing only `deploy/.env`: `docker compose up -d`. Limits: `docker compose up -d jupyterhub grader`.

With `dev.sh`: it installs no packages itself, so update them before starting it again (migrations and the
grader rebuild happen by themselves):

```bash
git pull                                  # then Ctrl+C in the terminal running dev.sh
pip install -r api/requirements.txt       # with the conda environment active
(cd frontend && npm install)
./dev.sh --lan
```

## Accounts from the command line

Most of it is done in the site (**Admin > Accounts**). The command line does all of it and is the way back
in when no admin can log in. Docker stack: prefix with `docker compose exec backend` (from `deploy/`);
`dev.sh`: run from `api/`.

```bash
python -m app.manage create-user admin --role teacher --admin              # first admin
python -m app.manage create-user msmith --role teacher --name "Mary Smith" # a teacher
python -m app.manage create-user --random                                  # a student, made-up username
python -m app.manage set-admin maria                                       # or: set-admin maria --remove
python -m app.manage set-password maria                                    # logs the account out everywhere
python -m app.manage list-users
```

From a script: `printf '%s\n' "$PASSWORD" | docker compose exec -T backend python -m app.manage create-user maria`.

After `set-admin`, that person logs out and in again (hub admin rights are decided when the hub session starts).
Who reset another admin's password or changed admin rights: `docker compose logs backend | grep "Admin "`
(kept only as long as that container lives).

## Backups

`./backup.sh`, from the project folder, saves the database and every notebook home to `~/cyberai-backups`:

```bash
./backup.sh                         # back up now
./backup.sh schedule                # once per server: every night at 11 pm (server time), kept 30 days
./backup.sh list                    # what there is; the newest should be from last night
./backup.sh restore                 # the newest, or a day: ./backup.sh restore 2026-12-18
```

Stop the site before restoring and start it again afterwards (`./dev.sh --lan` applies the migrations). The
state before a restore is saved first, as `<date>-before-restore`. For the Docker stack, put
`COMPOSE_FILE=deploy/docker-compose.yml` before each command. Backups are on the server's own disk: copy them
off it too, `rsync -a <user>@<server>:cyberai-backups/ ~/cyberai-backups/`. The project `README.md`, "Backups",
has the rest: a new server, a damaged database, what is not saved.

Students' working files are in the `jupyterhub-user-*` volumes, one per person, named after the hub user
with the dash written as `-2d`: student `s-33` is `jupyterhub-user-s-2d33`, teacher `t-1` is
`jupyterhub-user-t-2d1` (**Admin > Accounts** shows each account's hub user).

## Before an update goes out

```bash
conda activate CyberP && ./check.sh      # ruff, backend tests, tsc, ESLint; needs Docker
```

The tests use a Postgres of their own on port 5434 and refuse to run against the platform's.

## When something goes wrong

| What you see | Why, and what to do |
| --- | --- |
| Every login is refused | `APP_ORIGIN` is not exactly the typed address; with `--lan`, someone used `localhost` or another address than the printed one |
| Every page shows `ECONNREFUSED` for `/api` | Backend not started: `dev.sh` was run outside the conda environment |
| Nobody can log in locally | Docker is not running (accounts are in Postgres) |
| Site loads, notebooks do not | Hub's 8081 not reachable from the visitor: firewall, or use `dev-tunnel.sh` |
| Builds stop at "Failed to resolve 'pypi.org'" | Build with `--network=host` |
| A page errors after an update | Migrations not run |
| "could not be graded" | Grader was down or a job waited over an hour: **Run the autograder again** in the gradebook |
| "The notebook service returned an error" | One known cause: after an update the hub and the backend were not both rebuilt; `docker compose up -d --build` rebuilds both |

## Known issues

- **`deploy/scripts/reset-student.sh` does not find the home volume.** It looks for
  `jupyterhub-user-s-33`, but the hub names it `jupyterhub-user-s-2d33`, so it stops the person's servers and
  prints "Reset done" without archiving or removing anything. Until it is fixed, archive and remove a home by
  hand (stop their server in **Admin > JupyterHub** first):

  ```bash
  docker run --rm -v jupyterhub-user-s-2d33:/home:ro -v /srv/backups/student-homes:/backup alpine \
    tar czf /backup/s-33-$(date +%Y%m%d-%H%M%S).tgz -C /home .
  docker volume rm jupyterhub-user-s-2d33
  ```
- The password-lockout counters live in the backend's memory (a restart clears them; keep one uvicorn worker).
- GPU notebooks are off (`GPU_NOTEBOOKS=off`): GPU assignments open in the standard environment.

## Go-live checklist

- [ ] Two DNS names under one parent domain point at the server; 80 and 443 reachable
- [ ] `host-setup.sh` run (or Docker + firewall by hand)
- [ ] `deploy/.env` made with `make-env.sh`; the four addresses set; `APP_ORIGIN` exactly what people type
- [ ] Notebook images built
- [ ] `docker compose up -d --build`, migrations, first admin with a long, unique password
- [ ] Smoke test passed (autograded example submitted and scored), test account removed
- [ ] University proxy (if any): `trusted_proxies`, large requests, long waits
- [ ] `COMPOSE_FILE=deploy/docker-compose.yml ./backup.sh schedule`, and the backups copied off the server
