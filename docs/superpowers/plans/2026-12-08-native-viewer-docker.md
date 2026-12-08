# Native Viewer Docker Packaging Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build and publish a standalone Docker image for `garda_stand_native/demo`, deployable on a server separate from the generator and restricted to a trusted LAN.

**Architecture:** Add a dedicated Dockerfile and Compose project under `garda_stand_native`; build with the repository root as context so the container includes the shared `garda_stand` dialect/model package but starts only the native viewer. Add a separate GHCR workflow for a `-viewer` package. Mount local database configuration read-only, inject passwords through environment variables, run as non-root, and bind the published port to a configurable private host IP.

**Tech Stack:** Docker Engine, Docker Compose, `python:3.12-slim`, existing six-DBMS Python drivers, GitHub Actions + GHCR. No process supervisor, no generator container dependency, no UI/style changes.

**Spec:** `docs/superpowers/specs/2026-12-08-native-viewer-docker-design.md`

## Global Constraints

- The viewer runs independently; it must not require the generator container or start the standalone checker.
- Build context is the repository root; the Dockerfile is `garda_stand_native/Dockerfile`.
- Container port is `8080`; published host port defaults to `8081`.
- Host bind defaults to `127.0.0.1`; LAN deployment sets `VIEWER_BIND` to the server's private IP and restricts access with the server firewall. Never bind the host port to `0.0.0.0` by default.
- Local `garda_stand_native/demo/connections.json` is mounted read-only and excluded from the Docker build context.
- Database passwords are environment variables listed by `password_env` in the config; no password values enter the image, Git, logs, or command-line arguments.
- The DB accounts remain SELECT/metadata-only and the viewer read-only adapter remains enabled.
- Publish a separate image `ghcr.io/<owner>/<repo>-viewer`; do not alter the generator image name, build context, tags, or existing `docker.yml` workflow.
- Use a non-root container user and the existing `/healthz` endpoint for health checks.
- Local Docker CLI is unavailable in the current environment; validate Dockerfile/Compose/workflow statically and rely on the configured GH Actions build after the branch is pushed. The user performs runtime deployment checks.

## Review Focus

- Docker build context accidentally includes `demo/connections.json`, `.env`, or another secret file → ensure `.dockerignore` excludes them and Compose only mounts the local config read-only. (Tasks 1–2)
- Compose publishes the viewer on a public interface by default → default bind remains `127.0.0.1`; LAN access requires an explicit private IP. (Task 2)
- Container starts the generator/checker or relies on its network/service name → viewer command starts only `demo/server.py`; no `depends_on` or generator service links. (Tasks 1–2)
- Runtime import of `garda_stand.dialects` fails because build context is too narrow → build from repository root and copy the shared package. (Task 1)
- GHCR workflow overwrites/publishes the generator package instead of a separate viewer package → use the distinct `-viewer` image name and independent workflow. (Task 3)

---

### Task 1: Standalone viewer image

**Files:**
- Create: `garda_stand_native/Dockerfile`
- Modify: `.dockerignore`
- Test: `tests/test_native_docker.py`
- Reuse: `garda_stand_native/requirements.txt`, `garda_stand_native/demo/server.py`, `garda_stand/dialects.py`

**Interfaces:**
- Build command: `docker build -f garda_stand_native/Dockerfile -t garda-viewer .` from repository root.
- Container command: run `python /app/garda_stand_native/demo/server.py --config /app/garda_stand_native/demo/connections.json --host 0.0.0.0 --port 8080`.

- [x] **Step 1: Write failing packaging tests** asserting the Dockerfile uses Python 3.12 slim, copies `garda_stand` and `garda_stand_native/demo`, installs native requirements, uses a non-root user, exposes `8080`, and starts only the viewer entry point. Assert `.dockerignore` excludes local connection files and `.env` while keeping the safe `connections.example.json` available.
- [x] **Step 2: Run `python -m unittest tests.test_native_docker -v`** and confirm the tests fail because the standalone Dockerfile is absent.
- [x] **Step 3: Add the minimal Dockerfile and `.dockerignore` rules** from the above contract. Do not copy the repository root `Dockerfile` or generator entry point into the viewer image.
- [x] **Step 4: Run `python -m unittest tests.test_native_docker -v`** and confirm the image-structure tests pass.

### Task 2: Standalone Compose and local secrets

**Files:**
- Create: `garda_stand_native/docker-compose.yml`
- Create: `garda_stand_native/.env.example` with empty password values.
- Modify: `.gitignore` to ignore `garda_stand_native/.env`.
- Test: `tests/test_native_docker.py`

**Interfaces:**
- Start command, run from `garda_stand_native`: `docker compose up -d`.
- Compose builds from `..` (repository root), uses `garda_stand_native/Dockerfile`, maps `${VIEWER_BIND:-127.0.0.1}:${VIEWER_PORT:-8081}:8080`, mounts `./demo/connections.json:/app/garda_stand_native/demo/connections.json:ro`, and loads `./.env`.
- The Compose service has no `depends_on`, generator link, database container, checker process, or external network requirement.

- [x] **Step 1: Add failing Compose/config tests** for the separate viewer service, independent build context, loopback default bind, read-only config mount, environment-only secrets, `.env` ignore, and absence of generator dependencies.
- [x] **Step 2: Run `python -m unittest tests.test_native_docker -v`** and confirm the Compose/config tests fail.
- [x] **Step 3: Add the Compose file, empty-secret `.env.example`, and `.gitignore` rule**; do not check in a real `connections.json` or `.env`.
- [x] **Step 4: Run `python -m unittest tests.test_native_docker -v`** and confirm the Compose/config tests pass.

### Task 3: Separate GHCR image publication

**Files:**
- Create: `.github/workflows/docker-viewer.yml`
- Test: `tests/test_native_docker.py`

**Interfaces:**
- Image: `ghcr.io/${{ github.repository }}-viewer`.
- Trigger and tags match the existing generator Docker workflow: pushes to `main`, `master`, and `claude/**`; version tags `v*`; manual `workflow_dispatch`.
- Platforms: `linux/amd64` and `linux/arm64`.
- Build context: `.`; Dockerfile: `garda_stand_native/Dockerfile`.

- [x] **Step 1: Add failing workflow tests** asserting the viewer image suffix, independent Dockerfile, multi-platform build, GHCR write permission, trigger/tag parity, and that the generator workflow remains unchanged.
- [x] **Step 2: Run `python -m unittest tests.test_native_docker -v`** and confirm the workflow test fails before the workflow is added.
- [x] **Step 3: Add a separate GH Actions workflow** with `packages: write`, metadata tags, login, buildx, and a distinct viewer image; leave `.github/workflows/docker.yml` unchanged.
- [x] **Step 4: Run `python -m unittest tests.test_native_docker -v`** and confirm the workflow contract tests pass.

### Task 4: Documentation and final verification

**Files:**
- Modify: `garda_stand_native/README.md`
- Verify: `docker build`/`docker compose config` when Docker is available; otherwise report that local Docker validation could not run.

- [x] **Step 1: Document** separate local build, Compose launch, GHCR image pull/login, `.env` setup, the private-IP bind/firewall rule, read-only `connections.json` mount, and `/healthz`.
- [x] **Step 2: Run `python -m unittest discover -s tests -v`** and confirm the full suite passes.
- [x] **Step 3: Run `docker compose config` and `docker build -f garda_stand_native/Dockerfile -t garda-viewer .`** if the Docker CLI is installed. If unavailable, record that limitation and leave GH Actions as the Docker build verification.
- [x] **Step 4: Confirm** the generator Dockerfile, generator Compose workflow, UI CSS block, secrets, and database contents are unchanged/unincluded.
