"""Flask 애플리케이션 조립.

요청 처리 순서: 상관 ID 부여 → 세션 사용자 로드 → CSRF 확인 → 엔드포인트 → 보안 헤더 추가.
"""
from __future__ import annotations

import logging
import secrets
import uuid
from datetime import timedelta
from pathlib import Path

from flask import Flask, g, jsonify, request, send_from_directory, session

from . import __version__, db
from .api import ALL_BLUEPRINTS
from .api.common import ApiError
from .config import Settings, load_settings
from .security import crypto, rbac
from .services import api_tokens, evidence, users

STATIC_DIR = Path(__file__).parent / "web" / "static"
# CI 토큰으로 호출할 수 있는 API(모두 프로젝트 권한 확인을 거친다)
TOKEN_PATHS = ("/api/v1/projects/", "/api/v1/integrations/", "/api/v1/jobs", "/api/v1/test-runs/",
               "/api/v1/ai-evaluations/", "/api/v1/reports/")
PUBLIC_ENDPOINTS = {"/api/v1/auth/login", "/api/v1/auth/session", "/api/v1/health", "/api/v1/auth/mfa/verify",
                    "/api/v1/auth/accept-invite"}
log = logging.getLogger("axqa")


def init_storage(settings: Settings) -> str | None:
    """DB·암호화·객체저장소 초기화. 처음 설치면 관리자 계정을 만들고 초기 비밀번호를 돌려준다."""
    db.configure(settings.db_path)
    crypto.init(settings.master_key_file)
    evidence.init(settings.object_dir)
    db.migrate()
    rbac.sync_catalog()
    import os
    return users.ensure_initial_admin(settings.data_dir, os.environ.get("AXQA_ADMIN_PASSWORD"))


def _rate_limit(sec: dict, key: str | None = None) -> None:
    from .security import ratelimit
    wait = ratelimit.hit(key or f"user:{g.user['id']}", int(sec.get("rate_limit_per_min") or 0))
    if wait:
        raise ApiError(429, "TOO_MANY_REQUESTS", f"요청이 너무 많습니다. {wait}초 후 다시 시도하세요.")


def create_app(settings: Settings | None = None, start_worker: bool | None = None) -> Flask:
    settings = settings or load_settings()
    initial_password = init_storage(settings)
    if initial_password:
        log.warning("초기 관리자 계정이 생성되었습니다. 아이디 admin / 비밀번호는 %s 파일을 확인하세요.",
                    settings.data_dir / "INITIAL_ADMIN_PASSWORD.txt")

    app = Flask(__name__, static_folder=None)
    app.config.update(
        SECRET_KEY=settings.secret_key,
        SESSION_COOKIE_NAME="axqa_session",
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Strict",
        SESSION_COOKIE_SECURE=settings.session_cookie_secure,
        PERMANENT_SESSION_LIFETIME=timedelta(hours=settings.session_hours),
        MAX_CONTENT_LENGTH=settings.max_upload_mb * 1024 * 1024,
        JSON_AS_ASCII=False,
    )
    app.json.ensure_ascii = False
    app.extensions["axqa_settings"] = settings

    for bp in ALL_BLUEPRINTS:
        app.register_blueprint(bp, url_prefix="/api/v1")

    @app.before_request
    def _before():
        g.correlation_id = request.headers.get("X-Correlation-ID") or str(uuid.uuid4())
        g.user = None
        g.api_token = None
        if not request.path.startswith("/api/"):
            return None
        auth = request.headers.get("Authorization", "")
        if auth.startswith("Bearer "):
            # CI/CD 토큰 인증: 쿠키·CSRF 를 쓰지 않으며 권한은 api_tokens.TOKEN_PERMISSIONS 로 제한된다.
            token = api_tokens.authenticate(auth[7:].strip())
            user = db.one("SELECT * FROM users WHERE id = ? AND status = 'ACTIVE'", [token["created_by"]]) if token else None
            if not user:
                raise ApiError(401, "INVALID_TOKEN", "API 토큰이 유효하지 않거나 만료되었습니다.")
            if not request.path.startswith(TOKEN_PATHS):
                raise ApiError(403, "TOKEN_NOT_ALLOWED", "API 토큰으로 사용할 수 없는 API 입니다.")
            g.api_token = token
            g.user = {**user, "username": f"{user['username']} (token:{token['name']})", "must_change_password": 0}
            from .api.auth import security_settings
            _rate_limit(security_settings(), f"token:{token['id']}")
            return None
        uid = session.get("uid")
        if uid:
            row = db.one("SELECT * FROM users WHERE id = ?", [uid])
            # 비밀번호 변경·비활성화 시 기존 세션 무효화
            if row and row["status"] == "ACTIVE" and session.get("pwv") == row["password_changed_at"]:
                g.user = row
            else:
                session.clear()
        if request.path in PUBLIC_ENDPOINTS or request.path.startswith("/api/v1/webhooks/"):
            return None
        if g.user is None:
            raise ApiError(401, "UNAUTHENTICATED", "로그인이 필요합니다.")
        if request.method not in ("GET", "HEAD", "OPTIONS"):
            token = request.headers.get("X-CSRF-Token")
            if not token or not secrets.compare_digest(token, session.get("csrf", "")):
                raise ApiError(403, "CSRF_FAILED", "보안 토큰이 올바르지 않습니다. 페이지를 새로고침하세요.")
        if g.user["must_change_password"] and request.path not in (
                "/api/v1/auth/me", "/api/v1/auth/change-password", "/api/v1/auth/logout"):
            raise ApiError(403, "PASSWORD_CHANGE_REQUIRED", "비밀번호를 먼저 변경해야 합니다.")
        from .api.auth import mfa_setup_required, security_settings
        if request.path not in ("/api/v1/auth/me", "/api/v1/auth/logout", "/api/v1/auth/mfa/setup",
                                "/api/v1/auth/mfa/enable", "/api/v1/auth/change-password",
                                "/api/v1/auth/session") and mfa_setup_required(g.user):
            raise ApiError(403, "MFA_SETUP_REQUIRED", "관리자 계정은 2단계 인증(OTP)을 먼저 설정해야 합니다.")
        _rate_limit(security_settings())
        return None

    @app.after_request
    def _after(resp):
        resp.headers["X-Correlation-ID"] = getattr(g, "correlation_id", "")
        resp.headers["X-Content-Type-Options"] = "nosniff"
        resp.headers["X-Frame-Options"] = "DENY"
        resp.headers["Referrer-Policy"] = "same-origin"
        resp.headers["Content-Security-Policy"] = (
            "default-src 'self'; img-src 'self' data:; style-src 'self'; script-src 'self'; "
            "connect-src 'self'; frame-ancestors 'none'; base-uri 'self'; form-action 'self'")
        if request.path.startswith("/api/"):
            resp.headers["Cache-Control"] = "no-store"
        return resp

    @app.teardown_appcontext
    def _teardown(exc):
        db.close()

    @app.errorhandler(ApiError)
    def _api_error(err: ApiError):
        return jsonify({"code": err.code, "message": err.message, "correlationId": g.get("correlation_id"),
                        "details": err.details}), err.status

    @app.errorhandler(413)
    def _too_large(_):
        return jsonify({"code": "FILE_TOO_LARGE", "message": f"업로드 최대 크기({settings.max_upload_mb}MB)를 초과했습니다.",
                        "correlationId": g.get("correlation_id"), "details": []}), 413

    @app.errorhandler(404)
    def _not_found(_):
        if request.path.startswith("/api/"):
            return jsonify({"code": "NOT_FOUND", "message": "API 경로를 찾을 수 없습니다.",
                            "correlationId": g.get("correlation_id"), "details": []}), 404
        return _index()

    @app.errorhandler(405)
    def _method(_):
        return jsonify({"code": "METHOD_NOT_ALLOWED", "message": "허용되지 않은 메서드입니다.",
                        "correlationId": g.get("correlation_id"), "details": []}), 405

    @app.errorhandler(Exception)
    def _unexpected(err):
        from werkzeug.exceptions import HTTPException
        if isinstance(err, HTTPException):
            return jsonify({"code": err.name.upper().replace(" ", "_"), "message": err.description,
                            "correlationId": g.get("correlation_id"), "details": []}), err.code
        log.exception("unhandled error (correlation_id=%s)", g.get("correlation_id"))
        return jsonify({"code": "INTERNAL_ERROR", "message": "서버 내부 오류가 발생했습니다. 관리자에게 상관 ID를 전달하세요.",
                        "correlationId": g.get("correlation_id"), "details": []}), 500

    @app.get("/")
    def _index():
        resp = send_from_directory(STATIC_DIR, "index.html")
        resp.headers["Cache-Control"] = "no-cache"
        return resp

    @app.get("/static/<path:filename>")
    def _static(filename):
        resp = send_from_directory(STATIC_DIR, filename)
        resp.headers["Cache-Control"] = "no-cache"
        return resp

    @app.get("/healthz")
    def _healthz():
        return jsonify({"status": "UP", "version": __version__})

    @app.get("/readyz")
    def _readyz():
        try:
            db.scalar("SELECT 1")
            return jsonify({"status": "READY"})
        except Exception:
            return jsonify({"status": "NOT_READY"}), 503

    if start_worker if start_worker is not None else settings.embedded_worker:
        from .services.jobs import Worker
        worker = Worker(settings)
        worker.start()
        app.extensions["axqa_worker"] = worker
    return app
