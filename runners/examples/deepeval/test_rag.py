"""DeepEval RAG 평가 예제. 평가 모델(Judge)은 로컬 Ollama 사용 예:
   deepeval set-ollama qwen2.5:14b   (설치 후 1회)
AX-QA 는 DEEPEVAL_RESULTS_FOLDER 환경변수로 결과 저장 폴더를 지정해 실행한다.
"""
from deepeval import assert_test
from deepeval.metrics import AnswerRelevancyMetric, FaithfulnessMetric
from deepeval.test_case import LLMTestCase


def answer(question: str) -> tuple[str, list[str]]:
    # 실제로는 평가 대상 RAG 서비스를 호출한다.
    return "1년 이상 근무자는 15일의 연차를 받습니다.", ["1년 이상 근무자는 15일의 연차를 받는다."]


def test_annual_leave():
    output, contexts = answer("입사 1년차 연차는 며칠인가요?")
    case = LLMTestCase(input="입사 1년차 연차는 며칠인가요?", actual_output=output, retrieval_context=contexts)
    assert_test(case, [FaithfulnessMetric(threshold=0.7), AnswerRelevancyMetric(threshold=0.7)])
