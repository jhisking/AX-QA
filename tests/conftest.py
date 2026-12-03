"""공통 테스트 픽스처: 임시 데이터 폴더의 앱, 로그인된 클라이언트, 도우미."""
from __future__ import annotations

import os
from pathlib import Path

import pytest

from axqa import db
from axqa.app import create_app
from axqa.config import load_settings

FIXTURES = Path(__file__).parent / "fixtures"
ADMIN_PW = "Init!Pass2026"
NEW_PW = "Changed!Pass2026"


class Client:
    """CSRF 토큰을 자동으로 붙이는 테스트 클라이언트."""

    def __init__(self, app):
        self.c = app.test_client()
        self.csrf = None

    def login(self, username, password):
        r = self.c.post("/api/v1/auth/login", json={"username": username, "password": password})
        if r.status_code == 200:
            self.csrf = r.json["csrf_token"]
        return r

    def _h(self):
        return {"X-CSRF-Token": self.csrf or ""}

    def get(self, url, **kw):
        return self.c.get(url, **kw)

    def post(self, url, json=None, data=None, **kw):
        if data is not None:
            return self.c.post(url, data=data, headers=self._h(), content_type="multipart/form-data", **kw)
        return self.c.post(url, json=json if json is not None else {}, headers=self._h(), **kw)

    def put(self, url, json=None):
        return self.c.put(url, json=json or {}, headers=self._h())

    def patch(self, url, json=None):
        return self.c.patch(url, json=json or {}, headers=self._h())

    def delete(self, url):
        return self.c.delete(url, headers=self._h())


@pytest.fixture()
def settings(tmp_path):
    os.environ["AXQA_ADMIN_PASSWORD"] = ADMIN_PW
    s = load_settings(tmp_path / "data", runner_allowed_roots=[(tmp_path / "data" / "workspace").resolve(), tmp_path.resolve()])
    yield s
    db.close()


@pytest.fixture()
def app(settings):
    from axqa.security import ratelimit
    ratelimit.reset()  # 테스트 간 요청 제한 상태 초기화
    application = create_app(settings, start_worker=False)
    yield application
    db.close()


@pytest.fixture()
def admin(app):
    c = Client(app)
    assert c.login("admin", ADMIN_PW).status_code == 200
    r = c.post("/api/v1/auth/change-password", {"current_password": ADMIN_PW, "new_password": NEW_PW})
    assert r.status_code == 200, r.json
    return c


@pytest.fixture()
def project(admin):
    r = admin.post("/api/v1/projects", {"project_key": "PRJ1", "name": "테스트 프로젝트", "project_type": "AX"})
    assert r.status_code == 201, r.json
    return r.json


def make_user(admin, app, username, roles=None, project_id=None, project_role=None) -> Client:
    r = admin.post("/api/v1/users", {"username": username, "display_name": username, "platform_roles": roles or []})
    assert r.status_code == 201, r.json
    temp = r.json["temporary_password"]
    if project_id:
        assert admin.post(f"/api/v1/projects/{project_id}/members", {"user_id": r.json["id"], "role": project_role}).status_code == 200
    c = Client(app)
    assert c.login(username, temp).status_code == 200
    assert c.post("/api/v1/auth/change-password", {"current_password": temp, "new_password": "User!Pass2026x"}).status_code == 200
    return c


def upload(client, url, path: Path, **fields):
    data = {"files": (open(path, "rb"), path.name), **{k: str(v) for k, v in fields.items()}}
    return client.post(url, data=data)


def drain(app):
    from axqa.services import jobs
    return jobs.drain(app.extensions["axqa_settings"])
