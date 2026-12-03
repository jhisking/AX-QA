"""간단한 프로세스 내 요청 제한(고정 창, 1분). 명세 12.1 API rate limiting.
여러 서버로 확장하면 리버스 프록시(WAF) 의 제한 기능을 함께 사용한다."""
from __future__ import annotations

import threading
import time

_lock = threading.Lock()
_buckets: dict[str, tuple[int, int]] = {}


def hit(key: str, limit: int, window: int = 60) -> int | None:
    """허용되면 None, 초과하면 다시 시도할 수 있는 초를 돌려준다."""
    if limit <= 0:
        return None
    now = int(time.time())
    slot = now // window
    with _lock:
        cur_slot, count = _buckets.get(key, (slot, 0))
        if cur_slot != slot:
            cur_slot, count = slot, 0
        count += 1
        _buckets[key] = (cur_slot, count)
        if len(_buckets) > 50000:  # 메모리 보호
            for k in [k for k, v in _buckets.items() if v[0] != slot][:25000]:
                _buckets.pop(k, None)
    if count > limit:
        return window - (now % window)
    return None


def reset() -> None:
    with _lock:
        _buckets.clear()
