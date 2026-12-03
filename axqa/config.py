"""환경 변수 기반 설정.

모든 설정은 AXQA_ 접두사 환경 변수로 바꿀 수 있다. 폐쇄망 설치 시에는
data/axqa.env 파일(KEY=VALUE)을 두면 시작 시 읽는다. 환경 변수가 파일보다 우선한다.
"""
from __future__ import annotations

import os
import secrets
from dataclasses import dataclass, field
from pathlib import Path


def _load_env_file(path: Path) -> dict[str, str]:
    values: dict[str, str] = {}
    if not path.exists():
        return values
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        values[key.strip()] = value.strip().strip('"').strip("'")
    return values


def _bool(value: str | None, default: bool) -> bool:
    if value is None or value == "":
        return default
    return value.strip().lower() in ("1", "true", "yes", "on")


@dataclass
class Settings:
    data_dir: Path
    host: str = "0.0.0.0"
    port: int = 8080
    secret_key: str = ""
    master_key_file: Path = field(default_factory=Path)
    embedded_worker: bool = True
    worker_threads: int = 2
    worker_poll_seconds: float = 1.0
    default_job_timeout_sec: int = 1800
    max_upload_mb: int = 200
    session_cookie_secure: bool = False
    session_hours: int = 8
    login_max_failures: int = 5
    login_lock_minutes: int = 15
    # 러너가 실행할 수 있는 작업 폴더(;로 구분). 이 밖의 경로에서는 도구를 실행하지 않는다.
    runner_allowed_roots: list[Path] = field(default_factory=list)
    # 러너가 실행할 수 있는 실행 파일 이름 허용 목록
    runner_allowed_executables: list[str] = field(default_factory=list)
    # 외부(인터넷) LLM 호출 허용 여부. 기본 차단. 프로젝트 정책에서도 별도로 허용해야 한다.
    allow_external_llm: bool = False
    testing: bool = False

    @property
    def db_path(self) -> Path:
        return self.data_dir / "axqa.db"

    @property
    def object_dir(self) -> Path:
        return self.data_dir / "objects"

    @property
    def workspace_dir(self) -> Path:
        return self.data_dir / "workspace"


DEFAULT_EXECUTABLES = [
    "npx", "npx.cmd", "node", "playwright", "promptfoo", "k6", "k6.exe",
    "zap.sh", "zap.bat", "python", "python3", "python.exe", "deepeval",
    "great_expectations", "gx",
]


def load_settings(data_dir: str | os.PathLike | None = None, **overrides) -> Settings:
    base = Path(data_dir or os.environ.get("AXQA_DATA_DIR") or "data").resolve()
    base.mkdir(parents=True, exist_ok=True)
    env = {**_load_env_file(base / "axqa.env"), **os.environ}

    def get(name: str, default: str | None = None) -> str | None:
        return env.get(f"AXQA_{name}", default)

    roots_raw = get("RUNNER_ALLOWED_ROOTS", "")
    roots = [Path(p).resolve() for p in roots_raw.split(";") if p.strip()]
    exes_raw = get("RUNNER_ALLOWED_EXECUTABLES", "")
    exes = [e.strip() for e in exes_raw.split(",") if e.strip()] or list(DEFAULT_EXECUTABLES)

    settings = Settings(
        data_dir=base,
        host=get("HOST", "0.0.0.0"),
        port=int(get("PORT", "8080")),
        secret_key=get("SECRET_KEY", "") or _persistent_secret(base / "session.key"),
        master_key_file=Path(get("MASTER_KEY_FILE", str(base / "master.key"))),
        embedded_worker=_bool(get("EMBEDDED_WORKER"), True),
        worker_threads=int(get("WORKER_THREADS", "2")),
        default_job_timeout_sec=int(get("JOB_TIMEOUT_SEC", "1800")),
        max_upload_mb=int(get("MAX_UPLOAD_MB", "200")),
        session_cookie_secure=_bool(get("COOKIE_SECURE"), False),
        session_hours=int(get("SESSION_HOURS", "8")),
        login_max_failures=int(get("LOGIN_MAX_FAILURES", "5")),
        login_lock_minutes=int(get("LOGIN_LOCK_MINUTES", "15")),
        runner_allowed_roots=roots or [(base / "workspace").resolve()],
        runner_allowed_executables=exes,
        allow_external_llm=_bool(get("ALLOW_EXTERNAL_LLM"), False),
    )
    for key, value in overrides.items():
        setattr(settings, key, value)
    settings.object_dir.mkdir(parents=True, exist_ok=True)
    settings.workspace_dir.mkdir(parents=True, exist_ok=True)
    return settings


def _persistent_secret(path: Path) -> str:
    """세션 서명 키를 파일에 보관해 재시작 후에도 로그인 세션이 유지되도록 한다."""
    if path.exists():
        return path.read_text(encoding="utf-8").strip()
    value = secrets.token_hex(32)
    path.write_text(value, encoding="utf-8")
    try:
        os.chmod(path, 0o600)
    except OSError:
        pass
    return value
