"""민감정보 탐지·마스킹.

외부 LLM 전송 전, 증적 업로드 시, 도구 결과 저장 시 사용한다.
정규식 기반이므로 완전한 탐지를 보장하지 않는다. 프로젝트 정책상 원문 저장이 금지된
데이터는 아예 수집하지 않는 것이 우선이다(명세 2.2.2, 12.2).
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

# (이름, 패턴, 대체문자열) — 순서가 중요하다(구체적인 패턴 먼저).
PATTERNS: list[tuple[str, re.Pattern, str]] = [
    ("PRIVATE_KEY", re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----[\s\S]+?-----END [A-Z ]*PRIVATE KEY-----"), "[PRIVATE_KEY]"),
    ("JWT", re.compile(r"\beyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\b"), "[JWT]"),
    ("API_KEY", re.compile(r"\b(?:sk|pk|rk)-[A-Za-z0-9_-]{16,}\b|\bgh[pousr]_[A-Za-z0-9]{20,}\b|\bAKIA[0-9A-Z]{16}\b|\bsqu_[A-Za-z0-9]{20,}\b|\bxox[abp]-[A-Za-z0-9-]{10,}\b"), "[API_KEY]"),
    ("CREDENTIAL", re.compile(r"(?i)\b(password|passwd|pwd|secret|token|api[_-]?key|authorization)\b(\s*[:=]\s*|\s+)(\"?)(?!\[)[^\s\"',;]{3,}"), r"\1\2\3[REDACTED]"),
    ("RRN", re.compile(r"\b\d{6}[-\s]?[1-8]\d{6}\b"), "[주민등록번호]"),
    ("CARD", re.compile(r"\b(?:\d{4}[-\s]?){3}\d{4}\b"), "[카드번호]"),
    ("EMAIL", re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b"), "[이메일]"),
    ("PHONE", re.compile(r"\b01[016789][-\s.]?\d{3,4}[-\s.]?\d{4}\b|\b0\d{1,2}[-\s.]\d{3,4}[-\s.]\d{4}\b"), "[전화번호]"),
]


@dataclass
class MaskResult:
    text: str
    counts: dict[str, int]

    @property
    def total(self) -> int:
        return sum(self.counts.values())


def mask(text: str | None) -> MaskResult:
    if not text:
        return MaskResult(text or "", {})
    counts: dict[str, int] = {}
    for name, pattern, repl in PATTERNS:
        text, n = pattern.subn(repl, text)
        if n:
            counts[name] = counts.get(name, 0) + n
    return MaskResult(text, counts)


def mask_text(text: str | None) -> str:
    return mask(text).text


def contains_pii(text: str | None) -> bool:
    return mask(text).total > 0


SENSITIVE_QUERY_KEYS = {"token", "key", "apikey", "api_key", "password", "pwd", "secret", "session", "sid", "auth", "code", "email", "phone", "name"}


def sanitize_url(url: str | None) -> str:
    """URL에서 사용자 정보와 민감한 쿼리 값을 제거한다(명세 2.2.9)."""
    if not url:
        return ""
    try:
        parts = urlsplit(url)
    except ValueError:
        return mask_text(url)
    netloc = parts.hostname or ""
    if parts.port:
        netloc += f":{parts.port}"
    query = [
        (k, "***" if k.lower() in SENSITIVE_QUERY_KEYS or contains_pii(v) else v)
        for k, v in parse_qsl(parts.query, keep_blank_values=True)
    ]
    return urlunsplit((parts.scheme, netloc, mask_text(parts.path), urlencode(query), ""))
