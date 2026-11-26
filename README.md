# Naukri + ATS Resume Shortlisting Auditor

A self-hosted Flask app that scores a candidate resume against a target job
description using the **Naukri + ATS Recruiter Shortlisting Rulebook**
(100-point rubric) and returns a copy-paste-ready audit report.

- **Score** across four layers: ATS parsing (20) · Naukri Resdex alignment
  (25) · JD relevance & top-half impact (35) · impact & quantification (20).
- **Keyword gap table** between JD and resume.
- **Rewrites** for summary, skills list, and experience bullets.
- **Naukri profile checklist** (headline, tags, hygiene).
- **100% local** — LLM runs on your Linux server via **Ollama**. No data
  leaves the box.

---

## Stack

| Layer     | Tech                                   |
| :-------- | :------------------------------------- |
| Web       | Flask 3, Gunicorn, Jinja2              |
| LLM       | Ollama (`llama3.1:8b` by default)      |
| Parsing   | `pypdf`, `python-docx`                 |
| Render    | `markdown` + `bleach` (safe HTML)      |
| Packaging | Docker + Docker Compose (3 services)   |

---

## Quick start (Linux host)

> Requires Docker 24+ with the Compose plugin. For GPU: NVIDIA Container
> Toolkit on the host.

```bash
# 1. Grab the project (or scp it) onto the server
cd naukri-ats-auditor

# 2. Create your env file
cp .env.example .env
# edit FLASK_SECRET and (optionally) OLLAMA_MODEL

# 3. Build + run
docker compose up -d --build

# 4. Tail the model pull (first run only, ~2-5 GB download)
docker compose logs -f ollama-pull

# 5. Open the UI
#    http://<server-ip>:5000
```

Verify from the server:

```bash
curl http://127.0.0.1:5000/healthz
# {"model":"llama3.1:8b","model_available":true,"ollama_reachable":true,"status":"ok"}
```

---

## What's in the compose file

| Service        | What it does                                                           |
| :------------- | :--------------------------------------------------------------------- |
| `ollama`       | Persistent LLM server. Model cache stored in the `ollama_data` volume. |
| `ollama-pull`  | One-shot sidecar — waits for Ollama, then `ollama pull $OLLAMA_MODEL`. |
| `app`          | Flask + Gunicorn web app on port `5000`.                               |

The `ollama` port is bound to `127.0.0.1:11434` by default so it is **not
exposed to the internet**. The app reaches it over the private compose
network as `http://ollama:11434`.

### Switching the model

```bash
# in .env:
OLLAMA_MODEL=llama3.2:3b     # 2 GB, fast on CPU
# or
OLLAMA_MODEL=qwen2.5:7b      # strong reasoning
# or
OLLAMA_MODEL=phi3:mini       # tiny, CPU-only boxes

# Then:
docker compose up -d ollama-pull app
```

### Enabling GPU (optional)

1. Install the NVIDIA Container Toolkit on the host:
   <https://docs.nvidia.com/datacenter/cloud-native/container-toolkit/>
2. In `docker-compose.yml`, uncomment the `deploy.resources.reservations`
   block under the `ollama` service.
3. `docker compose up -d`.

---

## Using the app

1. Open `http://<server>:5000`.
2. **Upload a resume** (PDF, DOCX, or TXT), or paste the resume text.
3. **Paste the full JD** in the Job Description box.
4. (Optional) Paste Naukri profile metadata — current designation, total
   experience, notice period, location, CTC.
5. Click **Run audit**.

You get back a Markdown report on screen with:

1. Overall score (out of 100) + verdict.
2. Dealbreaker & hard-filter check.
3. Keyword gap table (`Must-Have` / `Nice-to-Have` / `Missing` / `Skills Only`).
4. Copy-paste rewrites for headline, summary, skills, and weak bullets.
5. Naukri profile update checklist (headline + tags + hygiene reminders).

Download it as `.md`, copy to clipboard, or print to PDF.

---

## Reverse-proxy & HTTPS (recommended for shared hosts)

Put Nginx or Caddy in front of port 5000 and terminate TLS there. Example
Nginx snippet:

```nginx
server {
  listen 443 ssl http2;
  server_name resume-audit.example.com;
  ssl_certificate     /etc/letsencrypt/live/resume-audit.example.com/fullchain.pem;
  ssl_certificate_key /etc/letsencrypt/live/resume-audit.example.com/privkey.pem;

  client_max_body_size 15m;

  location / {
    proxy_pass         http://127.0.0.1:5000;
    proxy_set_header   Host              $host;
    proxy_set_header   X-Real-IP         $remote_addr;
    proxy_set_header   X-Forwarded-For   $proxy_add_x_forwarded_for;
    proxy_set_header   X-Forwarded-Proto $scheme;
    proxy_read_timeout 15m;
    proxy_send_timeout 15m;
  }
}
```

Caddy equivalent:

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
}
```

---

## Local dev (no Docker)

```bash
python -m venv .venv
source .venv/bin/activate              # Windows: .venv\Scripts\Activate.ps1
pip install -r requirements.txt

# Start Ollama locally (host install):
#   https://ollama.com/download
ollama pull llama3.1:8b

export OLLAMA_HOST=http://localhost:11434
export OLLAMA_MODEL=llama3.1:8b
export FLASK_SECRET=dev

python app.py
# → http://localhost:5000
```

---

## Environment reference

| Variable             | Default               | Meaning                                                  |
| :------------------- | :-------------------- | :------------------------------------------------------- |
| `APP_PORT`           | `5000`                | Host port for the Flask app.                             |
| `FLASK_SECRET`       | `change-me-...`       | Flask session secret. Set to a long random string.        |
| `MAX_UPLOAD_MB`      | `10`                  | Hard limit on resume upload size.                         |
| `LOG_LEVEL`          | `INFO`                | Logger verbosity (`DEBUG` / `INFO` / `WARNING` / `ERROR`).|
| `OLLAMA_HOST`        | `http://ollama:11434` | Full URL of the Ollama API.                               |
| `OLLAMA_MODEL`       | `llama3.1:8b`         | Model tag to call.                                        |
| `OLLAMA_TIMEOUT`     | `900`                 | Seconds to wait for inference.                            |
| `OLLAMA_NUM_CTX`     | `8192`                | Context window.                                           |
| `OLLAMA_TEMPERATURE` | `0.2`                 | LLM temperature. Keep low for audit-style tasks.          |

---

## Project layout

```
naukri-ats-auditor/
├── app.py                       # Flask entrypoint, routes, markdown sanitisation
├── auditor/
│   ├── __init__.py
│   ├── parser.py                # PDF / DOCX / TXT text extraction
│   ├── prompt.py                # Rulebook as SYSTEM_PROMPT + user prompt builder
│   └── ollama_client.py         # Thin HTTP client for the Ollama /api/chat endpoint
├── templates/
│   ├── base.html
│   ├── index.html               # Upload form
│   └── report.html              # Rendered audit + copy/download/print actions
├── static/style.css             # Dark modern UI
├── requirements.txt
├── Dockerfile
├── docker-compose.yml           # ollama + ollama-pull + app
├── .env.example
├── .dockerignore
├── .gitignore
└── README.md
```

---

## Troubleshooting

**`ollama_reachable: false`** — the `ollama` container didn't come up. Check
`docker compose logs ollama`. On low-memory boxes (<4 GB RAM) Ollama OOMs
loading 7B/8B models; switch to `phi3:mini` or `llama3.2:3b`.

**`model_available: false`** — the one-shot pull failed. Run it again:
`docker compose run --rm ollama-pull`.

**Audit times out** — raise `OLLAMA_TIMEOUT` in `.env`, or pick a smaller
model. CPU-only inference on 8B models is 30-120s per audit.

**PDF parses as gibberish** — the PDF is a scanned image, not real text.
Run it through OCR first (e.g. `ocrmypdf input.pdf output.pdf`) or paste the
text manually into the "resume text" box.

**Report is empty / malformed** — small models sometimes drift from the
required Markdown schema. Try `qwen2.5:7b` or `llama3.1:8b`, and keep
`OLLAMA_TEMPERATURE` at `0.2` or below.

---

## Safety notes

- The model is instructed **never to fabricate** employers, degrees, dates,
  or metrics. Missing numbers come back as `[X%]`, `[N users]` placeholders.
- Resume content and JDs stay on your host — the app only talks to the
  local `ollama` container.
- The Flask app runs as a non-root user inside the container, with an
  upload size cap, bleach-sanitised HTML output, and no outbound network
  calls beyond the Ollama service.
