"""REST API (/api/v1). 영역별 Blueprint 를 여기서 모은다."""
from . import admin, ai, auth, defects, design, evidence, integrations, projects, quality, tests, traces

ALL_BLUEPRINTS = [auth.bp, admin.bp, projects.bp, integrations.bp, quality.bp, tests.bp, defects.bp, evidence.bp, ai.bp, design.bp, traces.bp]
