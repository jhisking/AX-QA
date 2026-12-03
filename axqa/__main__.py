"""명령행 진입점.

    python -m axqa serve            웹 서버 실행(기본: 내장 워커 포함)
    python -m axqa worker           작업 워커만 별도 실행(서버는 AXQA_EMBEDDED_WORKER=false)
    python -m axqa init             DB 초기화·마이그레이션(초기 관리자 생성)
    python -m axqa backup <파일.zip> DB·증적·키 백업
    python -m axqa restore <파일.zip> 백업 복구(서버 중지 상태에서)
    python -m axqa verify-audit     감사 로그 무결성 확인
    python -m axqa reset-password <아이디>  비상 시 임시 비밀번호 발급
"""
from __future__ import annotations

import argparse
import logging
import signal
import sqlite3
import sys
import tempfile
import time
import zipfile
from pathlib import Path

from . import __version__, db
from .config import load_settings


def cmd_serve(args) -> None:
    from .app import create_app
    settings = load_settings(args.data_dir)
    if args.port:
        settings.port = args.port
    if args.host:
        settings.host = args.host
    app = create_app(settings)
    print(f"AX-QA Platform {__version__} — http://{settings.host}:{settings.port}  (data: {settings.data_dir})")
    try:
        from waitress import serve
        serve(app, host=settings.host, port=settings.port, threads=args.threads, ident="AX-QA")
    except ImportError:
        logging.warning("waitress 가 설치되지 않아 개발용 서버로 실행합니다(운영 환경에서는 waitress 설치 권장).")
        app.run(host=settings.host, port=settings.port, threaded=True, use_reloader=False)


def cmd_worker(args) -> None:
    from .app import init_storage
    from .services.jobs import Worker
    settings = load_settings(args.data_dir)
    init_storage(settings)
    worker = Worker(settings, args.threads)
    worker.start()
    print(f"AX-QA worker started ({worker.threads} threads). Ctrl+C 로 종료")
    stop = {"flag": False}
    signal.signal(signal.SIGTERM, lambda *_: stop.update(flag=True))
    try:
        while not stop["flag"]:
            time.sleep(1)
    except KeyboardInterrupt:
        pass
    worker.stop()


def cmd_init(args) -> None:
    from .app import init_storage
    settings = load_settings(args.data_dir)
    pw = init_storage(settings)
    print(f"DB 준비 완료: {settings.db_path}")
    if pw:
        print(f"초기 관리자: admin / {pw}  (첫 로그인 시 변경 필요, {settings.data_dir / 'INITIAL_ADMIN_PASSWORD.txt'})")


def cmd_backup(args) -> None:
    settings = load_settings(args.data_dir)
    target = Path(args.file).resolve()
    with tempfile.TemporaryDirectory() as tmp:
        snapshot = Path(tmp) / "axqa.db"
        src = sqlite3.connect(str(settings.db_path))
        dst = sqlite3.connect(str(snapshot))
        src.backup(dst)  # 서버 실행 중에도 일관된 스냅샷
        dst.close()
        src.close()
        with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as z:
            z.write(snapshot, "axqa.db")
            for name in ("master.key", "session.key", "axqa.env"):
                p = settings.data_dir / name
                if p.exists():
                    z.write(p, name)
            for p in settings.object_dir.rglob("*"):
                if p.is_file():
                    z.write(p, f"objects/{p.relative_to(settings.object_dir).as_posix()}")
    print(f"백업 완료: {target}  (master.key 포함 — 백업 파일을 안전하게 보관하세요)")


def cmd_restore(args) -> None:
    settings = load_settings(args.data_dir)
    source = Path(args.file).resolve()
    if settings.db_path.exists() and not args.force:
        sys.exit("기존 데이터가 있습니다. 덮어쓰려면 --force 를 사용하세요(서버를 먼저 중지하세요).")
    with zipfile.ZipFile(source) as z:
        for member in z.namelist():
            dest = (settings.data_dir / member).resolve()
            if settings.data_dir.resolve() not in dest.parents:
                sys.exit(f"잘못된 백업 항목: {member}")
        z.extractall(settings.data_dir)
    for suffix in ("-wal", "-shm"):
        Path(str(settings.db_path) + suffix).unlink(missing_ok=True)
    print(f"복구 완료: {settings.data_dir}")


def cmd_reset_password(args) -> None:
    """관리자 비밀번호 분실 등 비상 시 서버 콘솔에서 임시 비밀번호를 발급한다(감사 로그 기록)."""
    from .app import init_storage
    from .security import passwords
    from .services import audit, users
    settings = load_settings(args.data_dir)
    init_storage(settings)
    row = db.one("SELECT id FROM users WHERE username = ?", [args.username])
    if not row:
        sys.exit(f"사용자를 찾을 수 없습니다: {args.username}")
    temp = passwords.generate_password()
    users.change_password(row["id"], None, temp, by_admin=True)
    audit.log("USER_PASSWORD_RESET_CLI", "user", row["id"], actor={"id": None, "username": "console"})
    db.close()
    print(f"{args.username} 임시 비밀번호: {temp}  (첫 로그인 시 변경 필요)")


def cmd_verify_audit(args) -> None:
    from .app import init_storage
    from .services import audit
    settings = load_settings(args.data_dir)
    init_storage(settings)
    result = audit.verify_chain()
    print(result)
    db.close()
    sys.exit(0 if result["valid"] else 1)


def main(argv: list[str] | None = None) -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    parser = argparse.ArgumentParser(prog="axqa", description=f"AX-QA Platform {__version__}")
    parser.add_argument("--data-dir", help="데이터 폴더(기본: AXQA_DATA_DIR 또는 ./data)")
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("serve")
    p.add_argument("--host")
    p.add_argument("--port", type=int)
    p.add_argument("--threads", type=int, default=8)
    p.set_defaults(func=cmd_serve)
    p = sub.add_parser("worker")
    p.add_argument("--threads", type=int)
    p.set_defaults(func=cmd_worker)
    sub.add_parser("init").set_defaults(func=cmd_init)
    p = sub.add_parser("backup")
    p.add_argument("file")
    p.set_defaults(func=cmd_backup)
    p = sub.add_parser("restore")
    p.add_argument("file")
    p.add_argument("--force", action="store_true")
    p.set_defaults(func=cmd_restore)
    sub.add_parser("verify-audit").set_defaults(func=cmd_verify_audit)
    p = sub.add_parser("reset-password")
    p.add_argument("username")
    p.set_defaults(func=cmd_reset_password)
    args = parser.parse_args(argv)
    args.func(args)


if __name__ == "__main__":
    main()
