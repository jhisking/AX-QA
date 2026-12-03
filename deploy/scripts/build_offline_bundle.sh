#!/usr/bin/env bash
# 인터넷이 되는 PC(또는 GitHub Actions)에서 폐쇄망 반입용 설치 패키지를 만든다.
# 결과: dist/axqa-offline-<버전>-<linux|windows>.zip  (소스 + 의존성 wheel + 설치 스크립트)
# 사용: deploy/scripts/build_offline_bundle.sh [linux|windows|all]
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
cd "$ROOT"
VERSION="$(python3 -c 'import axqa; print(axqa.__version__)')"
TARGETS="${1:-all}"
PYVERS="3.10 3.11 3.12 3.13"

build() {
  local os="$1"; shift
  local plats=("$@")
  local name="axqa-offline-${VERSION}-${os}"
  local out="dist/$name"
  rm -rf "$out" && mkdir -p "$out/wheels"
  for v in $PYVERS; do
    pip download --quiet --only-binary=:all: "${plats[@]/#/--platform=}" --python-version "$v" \
      --implementation cp -d "$out/wheels" -r requirements.txt -r requirements-ldap.txt
  done
  cp -r axqa requirements.txt requirements-ldap.txt README.md LICENSE "$out/"
  [ -f dist/axqa-sbom.cdx.json ] && cp dist/axqa-sbom.cdx.json "$out/"
  mkdir -p "$out/deploy" && cp -r deploy/systemd "$out/deploy/"
  cp -r docs/operations "$out/docs-operations"
  if [ "$os" = linux ]; then cp deploy/scripts/install.sh "$out/"; chmod +x "$out/install.sh"; else cp deploy/scripts/install.ps1 "$out/"; fi
  echo "$VERSION" > "$out/VERSION"
  (cd "$out/wheels" && ls > ../WHEELS.txt)
  find "$out" -name "__pycache__" -prune -exec rm -rf {} +
  (cd dist && rm -f "$name.zip" && python3 -m zipfile -c "$name.zip" "$name")
  (cd dist && sha256sum "$name.zip" > "$name.zip.sha256")
  echo "생성: dist/$name.zip"
}

[ "$TARGETS" = all ] || [ "$TARGETS" = linux ] && build linux manylinux2014_x86_64 manylinux_2_17_x86_64 manylinux_2_28_x86_64
[ "$TARGETS" = all ] || [ "$TARGETS" = windows ] && build windows win_amd64
true
