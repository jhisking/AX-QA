"""증적 저장(명세 4.9). 파일 본문은 객체 저장소, 메타데이터는 DB에 둔다.

객체 저장소는 LocalObjectStorage(로컬 디스크/NAS 마운트)를 기본으로 하며,
S3 호환 스토리지가 필요하면 같은 메서드(put_file/path/delete)를 구현한 클래스로 교체한다.
"""
from __future__ import annotations

import hashlib
import mimetypes
import shutil
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

from .. import db
from ..security import masking
from . import audit

TEXT_TYPES = (".txt", ".log", ".json", ".xml", ".csv", ".html", ".md", ".yaml", ".yml", ".js", ".ts", ".py")
CLASSIFICATIONS = ("PUBLIC", "INTERNAL", "CONFIDENTIAL", "SENSITIVE")


class LocalObjectStorage:
    def __init__(self, root: Path):
        self.root = root
        self.root.mkdir(parents=True, exist_ok=True)

    def _path(self, key: str) -> Path:
        path = (self.root / key).resolve()
        if self.root.resolve() not in path.parents:
            raise ValueError("잘못된 저장소 키")
        return path

    def put_file(self, source: Path) -> tuple[str, str, int]:
        """파일을 저장하고 (key, sha256, size)를 돌려준다."""
        digest = hashlib.sha256()
        size = 0
        with open(source, "rb") as fh:
            for chunk in iter(lambda: fh.read(1024 * 1024), b""):
                digest.update(chunk)
                size += len(chunk)
        sha = digest.hexdigest()
        key = f"{sha[:2]}/{uuid.uuid4().hex}"
        target = self._path(key)
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, target)
        return key, sha, size

    def path(self, key: str) -> Path:
        return self._path(key)

    def delete(self, key: str) -> None:
        p = self._path(key)
        if p.exists():
            p.unlink()


_storage: LocalObjectStorage | None = None
_tmp_dir: Path | None = None


def init(object_dir: Path) -> None:
    global _storage, _tmp_dir
    _storage = LocalObjectStorage(object_dir)
    _tmp_dir = object_dir.parent / "tmp"
    _tmp_dir.mkdir(parents=True, exist_ok=True)


def storage() -> LocalObjectStorage:
    assert _storage is not None, "evidence.init() 필요"
    return _storage


def tmp_path(suffix: str = "") -> Path:
    assert _tmp_dir is not None
    return _tmp_dir / f"{uuid.uuid4().hex}{suffix}"


def _detect_pii(path: Path, file_name: str) -> bool:
    if not file_name.lower().endswith(TEXT_TYPES) or path.stat().st_size > 5 * 1024 * 1024:
        return False
    text = path.read_text(encoding="utf-8", errors="ignore")
    return masking.contains_pii(text)


def store(project_id: int, entity_type: str, entity_id: int | None, file_name: str, source: Path,
          uploaded_by: int | None, classification: str = "INTERNAL", is_raw: bool = False,
          description: str | None = None, mime_type: str | None = None) -> int:
    if classification not in CLASSIFICATIONS:
        raise ValueError("classification")
    file_name = Path(file_name).name[:255] or "file"
    key, sha, size = storage().put_file(source)
    pii = _detect_pii(source, file_name)
    if pii and classification in ("PUBLIC", "INTERNAL"):
        classification = "SENSITIVE"  # 민감정보 패턴이 발견되면 자동 상향
    retention_days = db.scalar("SELECT evidence_retention_days FROM projects WHERE id = ?", [project_id]) or 1825
    retention = (datetime.now(timezone.utc) + timedelta(days=retention_days)).date().isoformat()
    eid = db.insert("evidence", {
        "project_id": project_id, "entity_type": entity_type, "entity_id": entity_id, "file_name": file_name,
        "storage_key": key, "mime_type": mime_type or mimetypes.guess_type(file_name)[0] or "application/octet-stream",
        "file_size": size, "sha256": sha, "classification": classification, "is_raw": is_raw,
        "pii_detected": pii, "description": description, "uploaded_by": uploaded_by,
        "retention_until": retention, "created_at": db.utcnow(),
    })
    audit.log("EVIDENCE_STORE", "evidence", eid, project_id,
              {"file": file_name, "sha256": sha, "size": size, "classification": classification, "pii": pii})
    return eid


def store_bytes(project_id: int, entity_type: str, entity_id: int | None, file_name: str, data: bytes,
                uploaded_by: int | None, **kwargs) -> int:
    tmp = tmp_path()
    tmp.write_bytes(data)
    try:
        return store(project_id, entity_type, entity_id, file_name, tmp, uploaded_by, **kwargs)
    finally:
        tmp.unlink(missing_ok=True)


def verify(evidence_row: dict) -> bool:
    """저장된 파일의 해시가 등록 당시와 같은지 확인한다."""
    path = storage().path(evidence_row["storage_key"])
    if not path.exists():
        return False
    digest = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest() == evidence_row["sha256"]
