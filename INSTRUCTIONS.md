# Naukri + ATS Resume Auditor — Complete Instructions

End-to-end setup, deployment, operations, and troubleshooting guide for the
self-hosted Flask auditor on a Linux server with Docker Compose + Ollama.

---

## Table of Contents

1. [What you are deploying](#1-what-you-are-deploying)
2. [Prerequisites](#2-prerequisites)
3. [Get the project onto the server](#3-get-the-project-onto-the-server)
4. [Configure `.env`](#4-configure-env)
5. [Build and start the stack](#5-build-and-start-the-stack)
6. [Verify everything is up](#6-verify-everything-is-up)
7. [Use the web app](#7-use-the-web-app)
8. [Switch the LLM model](#8-switch-the-llm-model)
9. [Enable GPU (optional, NVIDIA)](#9-enable-gpu-optional-nvidia)
10. [Reverse proxy + HTTPS](#10-reverse-proxy--https)
11. [Day-to-day operations](#11-day-to-day-operations)
12. [Backup and restore](#12-backup-and-restore)
13. [Update the app](#13-update-the-app)
14. [Security hardening](#14-security-hardening)
15. [Troubleshooting](#15-troubleshooting)
16. [Uninstall](#16-uninstall)
17. [Environment variable reference](#17-environment-variable-reference)
18. [File map](#18-file-map)

---

## 1. What you are deploying

Three Docker services on one Linux host:

| Service        | Image                 | Purpose                                              |
| :------------- | :-------------------- | :--------------------------------------------------- |
| `ollama`       | `ollama/ollama:latest`| Local LLM runtime. Model cache in a named volume.    |
| `ollama-pull`  | `ollama/ollama:latest`| One-shot: pulls the model on first boot, then exits. |
| `app`          | built from Dockerfile | Flask + Gunicorn on port 5000.                       |

Data flow: browser → `app` (port 5000) → `ollama` (internal network only) →
report rendered back to the browser. Nothing leaves the server.

---

## 2. Prerequisites

### Host

- Linux x86_64 (Ubuntu 22.04 / 24.04, Debian 12, RHEL 9, Rocky 9, or similar).
- **RAM**: 6 GB free for `llama3.1:8b`; 3 GB free for `llama3.2:3b` or `phi3:mini`.
- **Disk**: ≥ 10 GB free for the model cache + images.
- **CPU**: 4+ vCPU for usable response times without a GPU.
- **Network**: outbound HTTPS to `registry.ollama.ai` (for the one-time model pull) and Docker Hub (for images).

### Software

Docker 24+ with the Compose v2 plugin. Quick install on Ubuntu/Debian:

```bash
sudo apt-get update
sudo apt-get install -y ca-certificates curl gnupg
sudo install -m 0755 -d /etc/apt/keyrings
curl -fsSL https://download.docker.com/linux/ubuntu/gpg | \
    sudo gpg --dearmor -o /etc/apt/keyrings/docker.gpg
echo "deb [arch=$(dpkg --print-architecture) signed-by=/etc/apt/keyrings/docker.gpg] \
    https://download.docker.com/linux/ubuntu $(. /etc/os-release && echo $VERSION_CODENAME) stable" | \
    sudo tee /etc/apt/sources.list.d/docker.list > /dev/null
sudo apt-get update
sudo apt-get install -y docker-ce docker-ce-cli containerd.io docker-compose-plugin
sudo usermod -aG docker $USER
# Log out and back in once so the group membership takes effect.
```

Verify:

```bash
docker --version          # Docker version 24.x or newer
docker compose version    # Docker Compose version v2.x or newer
```

---

## 3. Get the project onto the server

Pick **one** of these — you built the project on your Windows box, so you
just need to ship the `naukri-ats-auditor/` folder to the Linux host.

### Option A — `scp` from Windows PowerShell

```powershell
# From C:\Users\N937262\Downloads\AICHAT
scp -r .\naukri-ats-auditor user@SERVER_IP:/home/user/
```

### Option B — Zip, upload, unzip

```powershell
# On Windows
Compress-Archive -Path .\naukri-ats-auditor -DestinationPath .\naukri-ats-auditor.zip
scp .\naukri-ats-auditor.zip user@SERVER_IP:/home/user/
```

```bash
# On the Linux server
sudo apt-get install -y unzip
unzip ~/naukri-ats-auditor.zip
cd ~/naukri-ats-auditor
```

### Option C — rsync (fastest if you'll iterate)

```bash
rsync -avz --exclude __pycache__ --exclude .venv ./naukri-ats-auditor/ user@SERVER_IP:/home/user/naukri-ats-auditor/
```

End state: you have `~/naukri-ats-auditor/` on the server, and `cd` into it.

---

## 4. Configure `.env`

```bash
cd ~/naukri-ats-auditor
cp .env.example .env
```

Open `.env` and set at minimum:

```ini
# REQUIRED — set to a long random string
FLASK_SECRET=REPLACE_WITH_$(openssl rand -hex 32)

# OPTIONAL — change if you want a faster/smaller model
OLLAMA_MODEL=llama3.1:8b

# OPTIONAL — change the host port if 5000 is taken
APP_PORT=5000
```

Generate a strong secret:

```bash
# Print a random 64-char hex string
openssl rand -hex 32
# → paste that value into FLASK_SECRET=
```

**Model picking cheat sheet:**

| Model            | Size   | RAM needed | Best for                               |
| :--------------- | :----- | :--------- | :------------------------------------- |
| `llama3.1:8b`    | 4.7 GB | 6 GB       | Default, best audit quality            |
| `qwen2.5:7b`     | 4.4 GB | 6 GB       | Strong reasoning, great keyword gap    |
| `llama3.2:3b`    | 2.0 GB | 3 GB       | CPU-only boxes, 3x faster than 8b      |
| `phi3:mini`      | 2.3 GB | 3 GB       | Tiny servers / smoke testing           |

---

## 5. Build and start the stack

```bash
cd ~/naukri-ats-auditor
docker compose up -d --build
```

What happens:

1. Docker **builds** the `app` image from your `Dockerfile` (~60-120s first time).
2. Docker **pulls** `ollama/ollama:latest`.
3. The `ollama` container starts and exposes its API on `127.0.0.1:11434`.
4. The `ollama-pull` sidecar waits for Ollama, then downloads the model.
   → **This takes 2-10 minutes depending on bandwidth**.
5. The `app` container starts Gunicorn on port 5000.

Follow the first-time model pull:

```bash
docker compose logs -f ollama-pull
```

You'll see something like:

```
Waiting for Ollama at http://ollama:11434 ...
Pulling model: llama3.1:8b
pulling manifest ... ... pulling model (4.7 GB) ... success
Model ready: llama3.1:8b
```

When that container exits with status 0, you're done.

```bash
docker compose ps
# NAME                  STATUS
# naukri-ollama         Up (healthy)
# naukri-ollama-pull    Exited (0)    ← expected
# naukri-ats-auditor    Up
```

---

## 6. Verify everything is up

```bash
# 1. App health
curl -s http://127.0.0.1:5000/healthz | python3 -m json.tool
# Expected:
# {
#   "status": "ok",
#   "ollama_reachable": true,
#   "model": "llama3.1:8b",
#   "model_available": true
# }

# 2. Ollama has the model
docker compose exec ollama ollama list
# NAME              ID           SIZE     MODIFIED
# llama3.1:8b       ...          4.7 GB   N minutes ago
```

Open a browser on your workstation:

```
http://<SERVER_PUBLIC_IP>:5000
```

> If you only want LAN access, make sure port 5000 is not open to the
> internet in your cloud security group / firewall. See
> [§14 Security hardening](#14-security-hardening).

---

## 7. Use the web app

1. **Upload a resume** — PDF, DOCX, or TXT (≤ 10 MB). Or paste the raw text.
2. **Paste the full Job Description** — title, required skills, preferred
   skills, experience range, location, responsibilities. The richer the JD,
   the better the audit.
3. **(Optional) Paste Naukri metadata**, one line per field:
   ```
   Current Designation: Senior DevOps Engineer
   Total Experience: 6 years
   Notice Period: 30 days
   Current Location: Bengaluru · Preferred: Bengaluru / Remote
   Current CTC: 18 LPA · Expected: 26 LPA
   ```
4. Click **Run audit**. First run takes 30-120s on CPU, 5-20s on GPU.
5. You get a rendered Markdown report with:
   - **Score / 100** and verdict.
   - **Dealbreaker & hard-filter check**.
   - **Keyword gap table** (`Must-Have` / `Nice-to-Have` / `Missing` / `Skills Only`).
   - **Copy-paste rewrites** for summary, skills, and weak bullets.
   - **Naukri headline + profile checklist**.
6. Actions at the top of the report:
   - **⬇ Download .md** — save as `resume-audit.md`.
   - **Copy Markdown** — copies the raw report to clipboard.
   - **Print / PDF** — the stylesheet has a print-mode optimisation.

---

## 8. Switch the LLM model

Edit `.env`:

```ini
OLLAMA_MODEL=llama3.2:3b
```

Pull the new model and restart the app (the old model stays cached in the
volume until you delete it):

```bash
docker compose up -d ollama-pull app
docker compose logs -f ollama-pull    # watch the pull complete
```

Verify:

```bash
curl -s http://127.0.0.1:5000/healthz | python3 -m json.tool
# "model": "llama3.2:3b", "model_available": true
```

To remove an unused model and reclaim disk space:

```bash
docker compose exec ollama ollama rm llama3.1:8b
```

---

## 9. Enable GPU (optional, NVIDIA)

Only if your server has an NVIDIA GPU and you want fast inference.

### 9a. Install the NVIDIA Container Toolkit on the host

```bash
# Ubuntu / Debian
distribution=$(. /etc/os-release;echo $ID$VERSION_ID)
curl -fsSL https://nvidia.github.io/libnvidia-container/gpgkey | \
    sudo gpg --dearmor -o /usr/share/keyrings/nvidia-container-toolkit-keyring.gpg
curl -s -L https://nvidia.github.io/libnvidia-container/stable/deb/nvidia-container-toolkit.list | \
    sed 's#deb https://#deb [signed-by=/usr/share/keyrings/nvidia-container-toolkit-keyring.gpg] https://#g' | \
    sudo tee /etc/apt/sources.list.d/nvidia-container-toolkit.list
sudo apt-get update
sudo apt-get install -y nvidia-container-toolkit
sudo nvidia-ctk runtime configure --runtime=docker
sudo systemctl restart docker
```

Test:

```bash
docker run --rm --gpus all nvidia/cuda:12.3.0-base-ubuntu22.04 nvidia-smi
# You should see your GPU in the table.
```

### 9b. Enable GPU in `docker-compose.yml`

Open `docker-compose.yml` and uncomment the block under the `ollama`
service:

```yaml
    deploy:
      resources:
        reservations:
          devices:
            - driver: nvidia
              count: all
              capabilities: [gpu]
```

Then:

```bash
docker compose up -d ollama
docker compose exec ollama nvidia-smi    # confirms GPU is visible inside the container
```

Audits that used to take 60s on CPU now take 5-10s.

---

## 10. Reverse proxy + HTTPS

For anything beyond local testing, put a reverse proxy in front of port 5000
and terminate TLS there. Two tested recipes:

### Option A — Nginx + Let's Encrypt (certbot)

```bash
sudo apt-get install -y nginx certbot python3-certbot-nginx
```

Create `/etc/nginx/sites-available/naukri-auditor.conf`:

```nginx
server {
    listen 80;
    server_name resume-audit.example.com;

    client_max_body_size 15m;

    location / {
        proxy_pass         http://127.0.0.1:5000;
        proxy_set_header   Host              $host;
        proxy_set_header   X-Real-IP         $remote_addr;
        proxy_set_header   X-Forwarded-For   $proxy_add_x_forwarded_for;
        proxy_set_header   X-Forwarded-Proto $scheme;
        # LLM calls can take minutes — crank the proxy timeouts.
        proxy_read_timeout 15m;
        proxy_send_timeout 15m;
    }
}
```

Enable + fetch the cert:

```bash
sudo ln -s /etc/nginx/sites-available/naukri-auditor.conf /etc/nginx/sites-enabled/
sudo nginx -t && sudo systemctl reload nginx
sudo certbot --nginx -d resume-audit.example.com
```

Certbot auto-renews via a systemd timer. Verify:

```bash
sudo systemctl status certbot.timer
```

### Option B — Caddy (auto-HTTPS, one file)

Install:

```bash
sudo apt-get install -y debian-keyring debian-archive-keyring apt-transport-https
curl -1sLf 'https://dl.cloudsmith.io/public/caddy/stable/gpg.key' | \
    sudo gpg --dearmor -o /usr/share/keyrings/caddy-stable-archive-keyring.gpg
curl -1sLf 'https://dl.cloudsmith.io/public/caddy/stable/debian.deb.txt' | \
    sudo tee /etc/apt/sources.list.d/caddy-stable.list
sudo apt-get update
sudo apt-get install -y caddy
```

Edit `/etc/caddy/Caddyfile`:

```caddy
resume-audit.example.com {
    reverse_proxy 127.0.0.1:5000 {
        transport http {
            read_timeout 15m
            write_timeout 15m
        }
    }
    request_body {
        max_size 15MB
    }
    encode zstd gzip
}
```

Reload:

```bash
sudo systemctl reload caddy
```

Caddy fetches and renews Let's Encrypt certs automatically.

### After the reverse proxy is up

Lock down direct access to port 5000 so only Nginx/Caddy on `127.0.0.1` can
reach the app. In `docker-compose.yml`, change:

```yaml
    ports:
      - "${APP_PORT:-5000}:5000"
```

to:

```yaml
    ports:
      - "127.0.0.1:${APP_PORT:-5000}:5000"
```

Then `docker compose up -d app`.

---

## 11. Day-to-day operations

```bash
# Status
docker compose ps

# Live logs
docker compose logs -f app
docker compose logs -f ollama

# Just the last 100 lines
docker compose logs --tail 100 app

# Restart one service
docker compose restart app

# Restart everything
docker compose restart

# Stop everything (keeps containers + volume)
docker compose stop

# Start again after stop
docker compose start

# Tear down containers (keeps the model volume!)
docker compose down

# Tear down AND delete the model volume
docker compose down -v
```

### Resource usage snapshot

```bash
docker stats --no-stream
```

### Shell into a container

```bash
docker compose exec app bash
docker compose exec ollama bash
```

### Run ad-hoc Ollama commands

```bash
docker compose exec ollama ollama list
docker compose exec ollama ollama ps          # loaded models
docker compose exec ollama ollama show llama3.1:8b
```

---

## 12. Backup and restore

The only stateful thing is the Ollama model cache. Everything else is in
Git / your source tree.

### Backup the model volume

```bash
docker run --rm \
    -v naukri-ats-auditor_ollama_data:/data \
    -v "$PWD":/backup \
    alpine tar czf /backup/ollama_data_$(date +%F).tgz -C /data .
```

(Volume name may differ — confirm with `docker volume ls`.)

### Restore

```bash
docker compose down
docker run --rm \
    -v naukri-ats-auditor_ollama_data:/data \
    -v "$PWD":/backup \
    alpine sh -c "cd /data && tar xzf /backup/ollama_data_YYYY-MM-DD.tgz"
docker compose up -d
```

---

## 13. Update the app

### Edit code, redeploy

```bash
cd ~/naukri-ats-auditor
# ...edit files...
docker compose up -d --build app
```

### Pull a newer Ollama runtime

```bash
docker compose pull ollama
docker compose up -d ollama
```

### Nothing changed, I just want fresh logs

```bash
docker compose restart app
docker compose logs -f app
```

---

## 14. Security hardening

A quick checklist for exposing this beyond `localhost`:

- [ ] **`FLASK_SECRET`** set to a 64-char random value (`openssl rand -hex 32`).
- [ ] **Reverse proxy with TLS** in front of the app (see §10). Do NOT publish
      port 5000 directly to the internet in production.
- [ ] **Bind the app port to localhost** only (`127.0.0.1:5000:5000`) once
      the reverse proxy is in place.
- [ ] **Firewall** — allow only 22 (SSH), 80, 443 inbound. On Ubuntu:
      ```bash
      sudo ufw allow OpenSSH
      sudo ufw allow 'Nginx Full'
      sudo ufw enable
      ```
- [ ] **Ollama** is already bound to `127.0.0.1:11434` in compose; keep it
      that way. Delete the whole `ports:` block under `ollama` if you don't
      need host access at all — the app still reaches it on the compose network.
- [ ] **Auth (if truly public)** — add HTTP Basic Auth in Nginx (`auth_basic`)
      or OAuth via `oauth2-proxy`. The Flask app itself has no login layer.
- [ ] **Resource limits** — on a small box, add `mem_limit: 5g` to the
      `ollama` service to prevent OOM-killing other workloads.
- [ ] **Keep images updated** — `docker compose pull && docker compose up -d`
      monthly.

---

## 15. Troubleshooting

### `/healthz` returns `ollama_reachable: false`

```bash
docker compose ps          # is `ollama` Up?
docker compose logs ollama # any crash? OOM?
```

Common causes: not enough RAM, port 11434 collision with a host-installed
Ollama. Fix: free up RAM or stop the host `ollama` service
(`sudo systemctl stop ollama`).

### `/healthz` returns `model_available: false`

```bash
docker compose run --rm ollama-pull
```

### Browser request hangs for a long time

LLM inference is just slow. Check:

```bash
docker compose exec ollama ollama ps
docker stats --no-stream ollama
```

Mitigations: switch to a smaller model (§8), enable GPU (§9), raise
`OLLAMA_TIMEOUT` in `.env` to 1800, or add `proxy_read_timeout 30m` to
Nginx.

### "Upload too large"

Increase both limits — they must match:

- `.env`: `MAX_UPLOAD_MB=20`
- Nginx: `client_max_body_size 25m;` (or Caddy `request_body { max_size 25MB }`)

Then `docker compose up -d app && sudo systemctl reload nginx`.

### Resume text looks like gibberish or is empty

The PDF is a scanned image, not real text. Either:

```bash
sudo apt-get install -y ocrmypdf
ocrmypdf input.pdf output.pdf
```

…or just paste the resume text into the "resume text" box.

### Report cut off / malformed Markdown

A smaller model drifted from the output schema. Fix one of:

- Switch to `llama3.1:8b` or `qwen2.5:7b`.
- Keep `OLLAMA_TEMPERATURE=0.2` or lower in `.env`.
- Raise `OLLAMA_NUM_CTX` to `12288` if your JD + resume is long.

### "Address already in use" on port 5000

```bash
sudo ss -tulpn | grep :5000     # find who has it
# change APP_PORT in .env, e.g. APP_PORT=5050
docker compose up -d app
```

### Clean slate

```bash
docker compose down -v          # also wipes the ollama model cache
docker system prune -f
docker compose up -d --build
```

---

## 16. Uninstall

```bash
cd ~/naukri-ats-auditor
docker compose down -v                     # stop containers + delete model volume
docker image rm naukri-ats-auditor:latest  # delete the app image
cd ..
rm -rf naukri-ats-auditor
```

Optionally remove Ollama and Python base images:

```bash
docker image rm ollama/ollama:latest python:3.11-slim
```

---

## 17. Environment variable reference

| Variable             | Default               | Meaning                                                    |
| :------------------- | :-------------------- | :--------------------------------------------------------- |
| `APP_PORT`           | `5000`                | Host port for the Flask app.                                |
| `FLASK_SECRET`       | `change-me-...`       | Flask session secret. **Set to a long random string.**      |
| `MAX_UPLOAD_MB`      | `10`                  | Hard limit on resume upload size.                           |
| `LOG_LEVEL`          | `INFO`                | `DEBUG` / `INFO` / `WARNING` / `ERROR`.                     |
| `OLLAMA_HOST`        | `http://ollama:11434` | URL of the Ollama API (compose internal).                   |
| `OLLAMA_MODEL`       | `llama3.1:8b`         | Model tag to call.                                          |
| `OLLAMA_TIMEOUT`     | `900`                 | Seconds to wait for inference.                              |
| `OLLAMA_NUM_CTX`     | `8192`                | Context window.                                             |
| `OLLAMA_TEMPERATURE` | `0.2`                 | LLM temperature. Keep low for audit-style tasks.            |

---

## 18. File map

```
naukri-ats-auditor/
├── app.py                       Flask entrypoint, routes, markdown sanitisation
├── auditor/
│   ├── __init__.py
│   ├── parser.py                PDF / DOCX / TXT text extraction
│   ├── prompt.py                Rulebook as SYSTEM_PROMPT + user prompt builder
│   └── ollama_client.py         HTTP client for Ollama /api/chat
├── templates/
│   ├── base.html                Shared layout, header, footer, flash messages
│   ├── index.html               Upload form (resume + JD + Naukri metadata)
│   └── report.html              Rendered audit + copy / download / print actions
├── static/style.css             Dark modern UI, print-friendly
├── requirements.txt             Pinned Python deps
├── Dockerfile                   Multi-stage, non-root user, healthcheck
├── docker-compose.yml           ollama + ollama-pull + app
├── .env.example                 Template — copy to .env and edit
├── .dockerignore
├── .gitignore
├── README.md                    Short overview
└── INSTRUCTIONS.md              ← this file
```

---

## Quick reference — one-screen cheat sheet

```bash
# ── Install ───────────────────────────────────────────────────────────
cd ~/naukri-ats-auditor
cp .env.example .env
nano .env                                   # set FLASK_SECRET
docker compose up -d --build
docker compose logs -f ollama-pull          # wait for model download

# ── Verify ────────────────────────────────────────────────────────────
curl http://127.0.0.1:5000/healthz
# → open http://<server>:5000 in a browser

# ── Operate ───────────────────────────────────────────────────────────
docker compose ps
docker compose logs -f app
docker compose restart app
docker compose down          # stop everything
docker compose up -d         # start everything

# ── Swap model ────────────────────────────────────────────────────────
sed -i 's/^OLLAMA_MODEL=.*/OLLAMA_MODEL=llama3.2:3b/' .env
docker compose up -d ollama-pull app

# ── Update code ───────────────────────────────────────────────────────
docker compose up -d --build app
```
