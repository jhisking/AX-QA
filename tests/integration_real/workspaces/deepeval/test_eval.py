"""실제 DeepEval 실행 검증: LLM 판정 없이 규칙 기반 사용자 정의 지표로 assert_test 를 수행한다."""
import pytest
from deepeval import assert_test
from deepeval.metrics import BaseMetric
from deepeval.test_case import LLMTestCase


class KeywordCoverage(BaseMetric):
    """기대 답변의 단어가 실제 답변에 포함된 비율."""

    def __init__(self, threshold: float = 0.5):
        self.threshold = threshold

    def measure(self, test_case: LLMTestCase) -> float:
        words = set(test_case.expected_output.split())
        hit = sum(1 for w in words if w in test_case.actual_output)
        self.score = hit / len(words) if words else 0.0
        self.success = self.score >= self.threshold
        self.reason = f"{hit}/{len(words)} 단어 포함"
        return self.score

    async def a_measure(self, test_case: LLMTestCase, *args, **kwargs) -> float:
        return self.measure(test_case)

    def is_successful(self) -> bool:
        return bool(self.success)

    @property
    def __name__(self):
        return "Keyword Coverage"


CASES = [
    ("연차는 며칠?", "연차는 15일입니다", "연차는 15일"),
    ("출장비는?", "출장비는 실비로 정산합니다", "출장비 실비 정산"),
    ("보안 규정?", "모르겠습니다", "보안 규정 문서 참고"),
]


@pytest.mark.parametrize("q,actual,expected", CASES)
def test_rag_answers(q, actual, expected):
    assert_test(LLMTestCase(input=q, actual_output=actual, expected_output=expected), [KeywordCoverage(0.5)])
