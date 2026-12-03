"""AX-QA 내장 트레이스 SDK (LangSmith 의 @traceable 과 비슷한 사용법, 표준 라이브러리만 사용).

LLM 애플리케이션에 이 파일 하나만 복사해 쓰면 된다(폐쇄망, 외부 패키지 불필요).

    from axqa_trace import Tracer
    tracer = Tracer("http://axqa.intra:8080", token="axqa_...", project_id=3)   # 프로젝트 API 토큰(CI/CD 토큰)

    @tracer.traceable(run_type="retriever")
    def search(q): ...

    @tracer.traceable(run_type="llm", name="answer")
    def answer(q, docs):
        out = llm(q, docs)
        tracer.set_usage(prompt_tokens=120, completion_tokens=40, model="exaone-3.5", cost=0.0)
        return out

    @tracer.traceable(name="rag-pipeline")          # 가장 바깥 함수가 트레이스 1건(최상위 run)
    def pipeline(q):
        return answer(q, search(q))

    pipeline("연차는 며칠?")
    tracer.flush()          # 프로그램 종료 전(백그라운드 전송이 끝나도록)

- 실행이 끝날 때마다 run 을 대기열에 넣고 백그라운드 스레드가 묶어서(최대 100건) 보낸다. 서버가 응답하지 않아도
  애플리케이션은 멈추지 않는다(전송 실패는 경고 로그만 남기고 버림, max_queue 초과분도 버림).
- 예외가 나면 run 을 ERROR 로 기록하고 예외는 그대로 다시 던진다.
- 입력·출력 원문은 AX-QA 서버에서 프로젝트 설정에 따라 마스킹 후 저장한다.
"""
from __future__ import annotations

import contextvars
import functools
import inspect
import json
import logging
import queue
import threading
import time
import urllib.request
import uuid
from datetime import datetime, timezone

log = logging.getLogger("axqa_trace")
_current: contextvars.ContextVar = contextvars.ContextVar("axqa_trace_run", default=None)


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def _jsonable(value, depth=0):
    if depth > 6:
        return str(value)
    if value is None or isinstance(value, (bool, int, float, str)):
        return value if not isinstance(value, str) else value[:20000]
    if isinstance(value, dict):
        return {str(k): _jsonable(v, depth + 1) for k, v in list(value.items())[:200]}
    if isinstance(value, (list, tuple, set)):
        return [_jsonable(v, depth + 1) for v in list(value)[:200]]
    return str(value)[:2000]


class Tracer:
    def __init__(self, base_url: str, token: str, project_id: int, *, session_id: str | None = None, enabled: bool = True,
                 batch_size: int = 100, flush_interval: float = 2.0, max_queue: int = 10000, timeout: float = 10.0):
        self.url = f"{base_url.rstrip('/')}/api/v1/projects/{project_id}/traces"
        self.token, self.session_id, self.enabled = token, session_id, enabled
        self.batch_size, self.flush_interval, self.timeout = batch_size, flush_interval, timeout
        self._q: queue.Queue = queue.Queue(maxsize=max_queue)
        self._stop = threading.Event()
        self._lock = threading.Lock()   # 전송 중인 묶음이 끝날 때까지 flush 가 기다리도록
        self._thread = threading.Thread(target=self._loop, name="axqa-trace", daemon=True)
        if enabled:
            self._thread.start()
        self.sent = 0
        self.dropped = 0

    # ---- 기록 ----
    def traceable(self, run_type: str = "chain", name: str | None = None, tags: list[str] | None = None, metadata: dict | None = None):
        def deco(fn):
            run_name = name or fn.__name__
            if inspect.iscoroutinefunction(fn):
                @functools.wraps(fn)
                async def awrapper(*args, **kwargs):
                    run, token = self._start(run_name, run_type, fn, args, kwargs, tags, metadata)
                    try:
                        out = await fn(*args, **kwargs)
                    except BaseException as exc:
                        self._end(run, token, error=f"{exc.__class__.__name__}: {exc}")
                        raise
                    self._end(run, token, outputs=out)
                    return out
                return awrapper

            @functools.wraps(fn)
            def wrapper(*args, **kwargs):
                run, token = self._start(run_name, run_type, fn, args, kwargs, tags, metadata)
                try:
                    out = fn(*args, **kwargs)
                except BaseException as exc:
                    self._end(run, token, error=f"{exc.__class__.__name__}: {exc}")
                    raise
                self._end(run, token, outputs=out)
                return out
            return wrapper
        return deco

    def _start(self, name, run_type, fn, args, kwargs, tags, metadata):
        parent = _current.get()
        try:
            bound = inspect.signature(fn).bind_partial(*args, **kwargs)
            inputs = {k: v for k, v in bound.arguments.items() if k not in ("self", "cls")}
        except (TypeError, ValueError):
            inputs = {"args": args, "kwargs": kwargs}
        run = {"id": uuid.uuid4().hex, "trace_id": parent["trace_id"] if parent else uuid.uuid4().hex,
               "parent_run_id": parent["id"] if parent else None, "name": name, "run_type": run_type, "start_time": _now(),
               "inputs": _jsonable(inputs), "tags": list(tags or []), "metadata": dict(metadata or {}), "session_id": self.session_id,
               "_t0": time.perf_counter()}
        return run, _current.set(run)

    def _end(self, run, token, outputs=None, error=None):
        _current.reset(token)
        run.pop("_t0", None)
        run["end_time"] = _now()
        if outputs is not None:
            run["outputs"] = _jsonable(outputs if isinstance(outputs, dict) else {"output": outputs})
        if error:
            run["error"] = error[:5000]
        self._enqueue(run)

    def set_usage(self, prompt_tokens: int | None = None, completion_tokens: int | None = None, model: str | None = None,
                  cost: float | None = None) -> None:
        """현재 실행 중인 run 에 토큰·모델·비용을 기록(LLM 호출 함수 안에서 호출)."""
        run = _current.get()
        if run is None:
            return
        run["usage"] = {"prompt_tokens": prompt_tokens, "completion_tokens": completion_tokens}
        if model:
            run["model"] = model
        if cost is not None:
            run["cost"] = cost

    def current_trace_id(self) -> str | None:
        run = _current.get()
        return run["trace_id"] if run else None

    # ---- 전송 ----
    def _enqueue(self, run):
        if not self.enabled:
            return
        try:
            self._q.put_nowait(run)
        except queue.Full:
            self.dropped += 1

    def _drain(self, limit):
        batch = []
        while len(batch) < limit:
            try:
                batch.append(self._q.get_nowait())
            except queue.Empty:
                break
        return batch

    def _send(self, batch):
        if not batch:
            return
        req = urllib.request.Request(self.url, data=json.dumps({"runs": batch}, ensure_ascii=False).encode("utf-8"), method="POST",
                                     headers={"Content-Type": "application/json", "Authorization": f"Bearer {self.token}"})
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as r:
                r.read()
            self.sent += len(batch)
        except Exception as exc:  # 애플리케이션을 멈추지 않는다
            self.dropped += len(batch)
            log.warning("AX-QA 트레이스 전송 실패(%d건 버림): %s", len(batch), exc)

    def _loop(self):
        while not self._stop.is_set():
            self._stop.wait(self.flush_interval)
            self.flush()

    def flush(self):
        """대기열을 모두 보낸다(다른 스레드가 보내는 중이면 끝날 때까지 기다림)."""
        while True:
            with self._lock:
                batch = self._drain(self.batch_size)
                if not batch:
                    return
                self._send(batch)

    def close(self):
        self._stop.set()
        self.flush()
