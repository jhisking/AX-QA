"""어댑터 등록부. 새 도구는 여기에 한 줄 추가한다."""
from __future__ import annotations

from .base import ToolAdapter
from .deepeval import DeepEvalAdapter
from .great_expectations import GreatExpectationsAdapter
from .junit import GenericJUnitAdapter, ToscaAdapter
from .k6 import K6Adapter
from .observability import GenericAIJsonAdapter, LangSmithAdapter, PhoenixAdapter
from .playwright import PlaywrightAdapter
from .promptfoo import PromptfooAdapter
from .sonarqube import SonarQubeAdapter
from .zap import ZapAdapter

ADAPTERS: dict[str, ToolAdapter] = {
    a.tool_type: a
    for a in (
        PlaywrightAdapter(), PromptfooAdapter(), SonarQubeAdapter(), K6Adapter(), ZapAdapter(),
        DeepEvalAdapter(), GreatExpectationsAdapter(), PhoenixAdapter(), LangSmithAdapter(), ToscaAdapter(),
        GenericJUnitAdapter(), GenericAIJsonAdapter(),
    )
}


def get(tool_type: str) -> ToolAdapter | None:
    return ADAPTERS.get(tool_type)


def describe_all() -> list[dict]:
    return [a.describe() for a in ADAPTERS.values()]
