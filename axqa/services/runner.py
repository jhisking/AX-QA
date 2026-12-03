"""격리 러너: 외부 도구 CLI 를 안전하게 실행한다(명세 4.6, 11.3, 20장 '악성 테스트 코드').

안전 장치
- 셸을 사용하지 않고 인자 목록(argv)으로만 실행한다(명령 주입 방지).
- 실행 파일 이름은 허용 목록(AXQA_RUNNER_ALLOWED_EXECUTABLES)에 있어야 한다.
- 작업 폴더는 허용 경로(AXQA_RUNNER_ALLOWED_ROOTS) 안에 있어야 한다.
- 환경변수는 최소 집합 + 어댑터가 지정한 값만 전달한다(서버의 비밀 환경변수 누출 방지).
- 시간 제한(timeout), 출력 크기 제한, 사용자 취소를 지원한다.
- Linux 에서는 메모리 상한(AXQA_RUNNER_MAX_MEMORY_MB)을 설정할 수 있다.
더 강한 격리가 필요하면 러너 서버를 분리하거나 컨테이너(Podman/Docker) 안에서 워커를 실행한다.
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from ..config import Settings
from ..security.masking import mask_text

PASS_ENV = ("PATH", "HOME", "USERPROFILE", "SYSTEMROOT", "SYSTEMDRIVE", "TEMP", "TMP", "TMPDIR", "LANG", "LC_ALL",
            "APPDATA", "LOCALAPPDATA", "PROGRAMFILES", "COMSPEC", "PATHEXT", "NODE_PATH", "JAVA_HOME",
            "PLAYWRIGHT_BROWSERS_PATH", "NODE_EXTRA_CA_CERTS", "SSL_CERT_FILE", "REQUESTS_CA_BUNDLE",
            "HTTP_PROXY", "HTTPS_PROXY", "NO_PROXY", "http_proxy", "https_proxy", "no_proxy", "VIRTUAL_ENV")
MAX_LOG_BYTES = 5 * 1024 * 1024


class RunnerError(Exception):
    pass


@dataclass
class RunOutcome:
    exit_code: int | None
    timed_out: bool
    cancelled: bool
    duration_sec: float
    log_path: Path


def check_allowed(settings: Settings, argv: list[str], cwd: Path) -> Path:
    if not argv:
        raise RunnerError("실행 명령이 비어 있습니다.")
    exe_name = Path(argv[0]).name
    if exe_name not in settings.runner_allowed_executables:
        raise RunnerError(f"허용되지 않은 실행 파일입니다: {exe_name} (AXQA_RUNNER_ALLOWED_EXECUTABLES)")
    try:
        real_cwd = Path(cwd).resolve(strict=True)
    except FileNotFoundError:
        raise RunnerError(f"작업 폴더가 없습니다: {cwd}") from None
    if not any(real_cwd == root or root in real_cwd.parents for root in settings.runner_allowed_roots):
        allowed = "; ".join(str(r) for r in settings.runner_allowed_roots)
        raise RunnerError(f"허용되지 않은 작업 폴더입니다: {real_cwd} (허용 경로: {allowed})")
    return real_cwd


def resolve_executable(argv: list[str], cwd: Path) -> list[str]:
    exe = argv[0]
    if os.sep in exe or "/" in exe:
        candidate = (cwd / exe).resolve() if not Path(exe).is_absolute() else Path(exe)
        return [str(candidate), *argv[1:]]
    local_bin = cwd / "node_modules" / ".bin" / exe
    if local_bin.exists():
        return [str(local_bin), *argv[1:]]
    found = shutil.which(exe)
    if not found:
        raise RunnerError(f"실행 파일을 찾을 수 없습니다: {exe} (러너 서버에 설치되어 있는지 확인)")
    return [found, *argv[1:]]


def _limits():  # pragma: no cover - 플랫폼 의존
    mb = os.environ.get("AXQA_RUNNER_MAX_MEMORY_MB")
    if not mb or sys.platform == "win32":
        return None

    def apply():
        import resource
        limit = int(mb) * 1024 * 1024
        resource.setrlimit(resource.RLIMIT_AS, (limit, limit))
    return apply


def run(settings: Settings, argv: list[str], cwd: Path, env: dict[str, str], timeout_sec: int, log_path: Path,
        is_cancelled: Callable[[], bool] = lambda: False, secrets_to_mask: list[str] | None = None) -> RunOutcome:
    real_cwd = check_allowed(settings, argv, cwd)
    full_argv = resolve_executable(argv, real_cwd)
    child_env = {k: os.environ[k] for k in PASS_ENV if k in os.environ}
    child_env.setdefault("PYTHONIOENCODING", "utf-8")
    child_env.update(env)
    log_path.parent.mkdir(parents=True, exist_ok=True)
    started = time.monotonic()
    timed_out = cancelled = False
    with open(log_path, "wb") as log:
        log.write(f"$ {' '.join(argv)}\n(cwd={real_cwd})\n\n".encode())
        log.flush()
        try:
            proc = subprocess.Popen(full_argv, cwd=str(real_cwd), env=child_env, stdout=log, stderr=subprocess.STDOUT,
                                    stdin=subprocess.DEVNULL, preexec_fn=_limits(),
                                    creationflags=getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0))
        except OSError as exc:
            raise RunnerError(f"실행 실패: {exc}") from None
        while proc.poll() is None:
            if time.monotonic() - started > timeout_sec:
                timed_out = True
                break
            if is_cancelled():
                cancelled = True
                break
            if log_path.stat().st_size > MAX_LOG_BYTES * 4:
                break
            time.sleep(0.5)
        if proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(timeout=10)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait()
    _finalize_log(log_path, secrets_to_mask or [])
    return RunOutcome(proc.returncode, timed_out, cancelled, round(time.monotonic() - started, 2), log_path)


def _finalize_log(log_path: Path, secrets_to_mask: list[str]) -> None:
    """로그 크기를 제한하고 비밀값·개인정보를 마스킹한다."""
    data = log_path.read_bytes()
    if len(data) > MAX_LOG_BYTES:
        data = data[:MAX_LOG_BYTES // 2] + b"\n...[log truncated]...\n" + data[-MAX_LOG_BYTES // 2:]
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:  # Windows 콘솔 코드페이지(cp949 등) 출력 대응
        import locale
        text = data.decode(locale.getpreferredencoding(False) or "utf-8", "replace")
    for s in secrets_to_mask:
        if s and len(s) >= 4:
            text = text.replace(s, "[SECRET]")
    log_path.write_text(mask_text(text), encoding="utf-8")


def run_version(settings: Settings, argv: list[str], cwd: Path, log_dir: Path) -> tuple[bool, str]:
    log = log_dir / f"version-{time.time_ns()}.log"
    try:
        outcome = run(settings, argv, cwd, {}, 60, log)
    except RunnerError as exc:
        return False, str(exc)
    output = log.read_text(encoding="utf-8").split("\n\n", 1)[-1].strip()
    log.unlink(missing_ok=True)
    if outcome.exit_code != 0:
        return False, f"버전 확인 실패(exit {outcome.exit_code}): {output[-300:]}"
    line = next((ln for ln in output.splitlines() if ln.strip()), "")
    return True, line.replace("Version", "").strip()[:60]
