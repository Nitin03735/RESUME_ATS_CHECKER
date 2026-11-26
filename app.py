"""Flask entrypoint for the Naukri + ATS Resume Shortlisting Auditor."""
from __future__ import annotations

import logging
import os
from pathlib import Path

import bleach
import markdown as md
from dotenv import load_dotenv
from flask import (
    Flask,
    Response,
    flash,
    jsonify,
    redirect,
    render_template,
    request,
    url_for,
)
from werkzeug.utils import secure_filename

from auditor.ollama_client import OllamaClient, OllamaError
from auditor.parser import extract_text
from auditor.prompt import SYSTEM_PROMPT, build_user_prompt

load_dotenv()

logging.basicConfig(
    level=os.environ.get("LOG_LEVEL", "INFO"),
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
log = logging.getLogger("naukri-auditor")

ALLOWED_EXTENSIONS = {".pdf", ".docx", ".txt"}
MAX_UPLOAD_MB = int(os.environ.get("MAX_UPLOAD_MB", "10"))


def create_app() -> Flask:
    app = Flask(__name__)
    app.secret_key = os.environ.get("FLASK_SECRET", "dev-only-change-me")
    app.config["MAX_CONTENT_LENGTH"] = MAX_UPLOAD_MB * 1024 * 1024

    ollama = OllamaClient(
        host=os.environ.get("OLLAMA_HOST", "http://localhost:11434"),
        model=os.environ.get("OLLAMA_MODEL", "llama3.1:8b"),
        timeout=int(os.environ.get("OLLAMA_TIMEOUT", "600")),
        num_ctx=int(os.environ.get("OLLAMA_NUM_CTX", "8192")),
        temperature=float(os.environ.get("OLLAMA_TEMPERATURE", "0.2")),
    )

    allowed_tags = sorted(set(bleach.sanitizer.ALLOWED_TAGS) | {
        "p", "h1", "h2", "h3", "h4", "h5", "h6", "pre", "code", "table",
        "thead", "tbody", "tr", "th", "td", "hr", "br", "span", "div", "img",
    })
    allowed_attrs = {
        "*": ["class"],
        "a": ["href", "title", "rel"],
        "code": ["class"],
        "th": ["align"],
        "td": ["align"],
    }

    @app.errorhandler(413)
    def too_large(_e) -> tuple[str, int]:  # pragma: no cover
        flash(f"Upload too large. Max size is {MAX_UPLOAD_MB} MB.", "error")
        return redirect(url_for("index")), 413

    @app.route("/", methods=["GET"])
    def index() -> str:
        return render_template(
            "index.html",
            max_mb=MAX_UPLOAD_MB,
            default_model=ollama.model,
        )

    @app.route("/audit", methods=["POST"])
    def audit():
        jd = (request.form.get("job_description") or "").strip()
        resume_text_input = (request.form.get("resume_text") or "").strip()
        naukri_meta = (request.form.get("naukri_metadata") or "").strip()

        if not jd:
            flash("Job description is required.", "error")
            return redirect(url_for("index"))

        resume_text = ""
        resume_source = "none"
        file = request.files.get("resume_file")
        if file and file.filename:
            filename = secure_filename(file.filename)
            ext = Path(filename).suffix.lower()
            if ext not in ALLOWED_EXTENSIONS:
                flash(f"Unsupported file type: {ext or '(no extension)'}. "
                      "Use PDF, DOCX, or TXT.", "error")
                return redirect(url_for("index"))
            try:
                resume_text = extract_text(file.stream, ext)
                resume_source = f"file:{filename}"
            except Exception as e:  # pragma: no cover - surfaced to UI
                log.exception("Resume parsing failed")
                flash(f"Failed to parse resume: {e}", "error")
                return redirect(url_for("index"))

        if not resume_text and resume_text_input:
            resume_text = resume_text_input
            resume_source = "pasted"

        if not resume_text:
            flash("Please upload a resume file or paste resume text.", "error")
            return redirect(url_for("index"))

        if len(resume_text) < 200:
            flash("Resume text looks too short to audit (under 200 characters). "
                  "Check that the file extracted correctly.", "error")
            return redirect(url_for("index"))

        user_prompt = build_user_prompt(jd, resume_text, naukri_meta)

        log.info(
            "Running audit: model=%s resume_source=%s resume_chars=%d jd_chars=%d",
            ollama.model, resume_source, len(resume_text), len(jd),
        )
        try:
            report_md = ollama.chat(SYSTEM_PROMPT, user_prompt)
        except OllamaError as e:
            log.error("Ollama call failed: %s", e)
            flash(str(e), "error")
            return redirect(url_for("index"))

        # Strip accidental leading ```markdown fences that some models emit.
        cleaned = _strip_outer_fence(report_md)

        html_report = md.markdown(
            cleaned,
            extensions=["tables", "fenced_code", "sane_lists", "nl2br"],
        )
        html_report = bleach.clean(
            html_report,
            tags=allowed_tags,
            attributes=allowed_attrs,
            strip=True,
        )

        return render_template(
            "report.html",
            report_html=html_report,
            report_md=cleaned,
            model=ollama.model,
        )

    @app.route("/report.md", methods=["POST"])
    def download_markdown() -> Response:
        content = (request.form.get("report_md") or "").strip()
        if not content:
            return Response("empty report", status=400)
        return Response(
            content,
            mimetype="text/markdown; charset=utf-8",
            headers={"Content-Disposition": "attachment; filename=resume-audit.md"},
        )

    @app.route("/healthz")
    def healthz():
        ok = ollama.health()
        has = ollama.has_model() if ok else False
        payload = {
            "status": "ok" if (ok and has) else "degraded",
            "ollama_reachable": ok,
            "model": ollama.model,
            "model_available": has,
        }
        return jsonify(payload), (200 if (ok and has) else 503)

    return app


def _strip_outer_fence(text: str) -> str:
    """If the model wrapped the whole report in ```markdown ... ``` remove it."""
    t = text.strip()
    if t.startswith("```"):
        first_newline = t.find("\n")
        if first_newline > 0 and t.endswith("```"):
            return t[first_newline + 1 : -3].strip()
    return t


app = create_app()


if __name__ == "__main__":  # pragma: no cover
    app.run(host="0.0.0.0", port=5000, debug=False)
