#!/usr/bin/env python3
"""SBOM(소프트웨어 자재명세서) 생성 — CycloneDX 1.5 JSON (명세 12.1 'SBOM 및 의존성 라이선스 확인').

현재 Python 환경에 설치된 패키지 중 requirements 파일에서 시작하는 의존성 전체를 수집해
이름·버전·라이선스·purl 을 기록한다. 릴리스 시 GitHub Actions 가 생성해 첨부한다.

    python tools/gen_sbom.py -r requirements.txt -r requirements-ldap.txt -o dist/axqa-sbom.cdx.json
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import uuid
from datetime import datetime, timezone
from importlib import metadata
from pathlib import Path

for _stream in (sys.stdout, sys.stderr):  # Windows 콘솔(cp1252 등)에서도 한글 출력
    try:
        _stream.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, ValueError):
        pass

ROOT = Path(__file__).resolve().parents[1]
NAME_RE = re.compile(r"^\s*([A-Za-z0-9][A-Za-z0-9._-]*)")


def _norm(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


def requirement_names(files: list[str]) -> list[str]:
    names = []
    for f in files:
        for line in Path(f).read_text(encoding="utf-8").splitlines():
            line = line.split("#", 1)[0].strip()
            if not line or line.startswith("-"):
                continue
            m = NAME_RE.match(line)
            if m:
                names.append(m.group(1))
    return names


def closure(names: list[str]) -> dict[str, metadata.Distribution]:
    seen: dict[str, metadata.Distribution] = {}
    stack = list(names)
    while stack:
        name = stack.pop()
        key = _norm(name)
        if key in seen:
            continue
        try:
            dist = metadata.distribution(name)
        except metadata.PackageNotFoundError:
            print(f"경고: 설치되지 않은 패키지 {name}", file=sys.stderr)
            continue
        seen[key] = dist
        for req in dist.requires or []:
            if "extra ==" in req:
                continue
            if ";" in req:  # 환경 마커(python_version 등) 평가
                try:
                    from packaging.requirements import Requirement
                    if not Requirement(req).marker.evaluate():
                        continue
                except Exception:
                    pass
            m = NAME_RE.match(req)
            if m:
                stack.append(m.group(1))
    return seen


def license_of(dist: metadata.Distribution) -> str:
    md = dist.metadata
    expr = md.get("License-Expression")
    if expr:
        return expr
    lic = (md.get("License") or "").strip()
    if lic and len(lic) < 80 and "\n" not in lic:
        return lic
    classifiers = [c.split("::")[-1].strip() for c in md.get_all("Classifier") or [] if c.startswith("License ::")]
    return ", ".join(classifiers) or "UNKNOWN"


def build(files: list[str]) -> dict:
    sys.path.insert(0, str(ROOT))
    from axqa import __version__
    comps = []
    for key, dist in sorted(closure(requirement_names(files)).items()):
        comps.append({"type": "library", "name": dist.metadata["Name"], "version": dist.version,
                      "purl": f"pkg:pypi/{key}@{dist.version}",
                      "licenses": [{"license": {"name": license_of(dist)}}]})
    return {
        "bomFormat": "CycloneDX", "specVersion": "1.5", "serialNumber": f"urn:uuid:{uuid.uuid4()}", "version": 1,
        "metadata": {"timestamp": datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
                     "component": {"type": "application", "name": "axqa-platform", "version": __version__,
                                   "licenses": [{"license": {"id": "Apache-2.0"}}]}},
        "components": comps,
    }


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("-r", action="append", default=None)
    ap.add_argument("-o", default="-")
    a = ap.parse_args()
    bom = build(a.r or [str(ROOT / "requirements.txt")])
    text = json.dumps(bom, ensure_ascii=False, indent=2)
    if a.o == "-":
        print(text)
    else:
        Path(a.o).parent.mkdir(parents=True, exist_ok=True)
        Path(a.o).write_text(text, encoding="utf-8")
        print(f"SBOM {len(bom['components'])}개 구성요소 → {a.o}")
