"""Bộ phát tin thời gian thực (SSE). Nằm sau một giao diện để sau này thay bằng Redis khi chạy nhiều instance.

Bản hiện tại chạy trong một tiến trình: mỗi kết nối SSE là một hàng đợi asyncio; code đồng bộ (route chạy trong
threadpool) phát tin qua `call_soon_threadsafe`. Hàng đợi đầy thì bỏ sự kiện (client sẽ tự đồng bộ lại khi kết nối lại).
"""
import asyncio
import threading
from typing import Protocol

MAX_STREAMS_PER_USER = 5
QUEUE_SIZE = 200


class Broker(Protocol):
    def subscribe(self, user_id: int) -> "Subscription | None": ...
    def unsubscribe(self, sub: "Subscription") -> None: ...
    def publish(self, user_ids: list[int], event: dict) -> None: ...


class Subscription:
    def __init__(self, user_id: int, loop: asyncio.AbstractEventLoop):
        self.user_id = user_id
        self.loop = loop
        self.queue: asyncio.Queue = asyncio.Queue(maxsize=QUEUE_SIZE)
        self.dropped = False  # đã bỏ sự kiện vì đầy: client cần đồng bộ lại

    def _put(self, event: dict) -> None:
        try:
            self.queue.put_nowait(event)
        except asyncio.QueueFull:
            self.dropped = True


class InProcessBroker:
    def __init__(self) -> None:
        self._subs: dict[int, set[Subscription]] = {}
        self._lock = threading.Lock()

    def subscribe(self, user_id: int) -> Subscription | None:
        """None nếu user đã mở quá nhiều kết nối."""
        sub = Subscription(user_id, asyncio.get_running_loop())
        with self._lock:
            subs = self._subs.setdefault(user_id, set())
            if len(subs) >= MAX_STREAMS_PER_USER:
                return None
            subs.add(sub)
        return sub

    def unsubscribe(self, sub: Subscription) -> None:
        with self._lock:
            subs = self._subs.get(sub.user_id)
            if subs:
                subs.discard(sub)
                if not subs:
                    del self._subs[sub.user_id]

    def publish(self, user_ids: list[int], event: dict) -> None:
        """Gọi được từ luồng bất kỳ."""
        with self._lock:
            targets = [s for uid in set(user_ids) for s in self._subs.get(uid, ())]
        for sub in targets:
            try:
                sub.loop.call_soon_threadsafe(sub._put, event)
            except RuntimeError:  # vòng lặp đã đóng
                pass

    def connections(self, user_id: int) -> int:
        with self._lock:
            return len(self._subs.get(user_id, ()))


broker: Broker = InProcessBroker()
