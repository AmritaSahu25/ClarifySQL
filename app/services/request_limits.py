"""In-process rolling budgets for the single-worker public results service."""
from collections import deque
from threading import Lock
from time import monotonic


class RequestLimits:
    def __init__(self, clock=monotonic):
        self.clock = clock
        self.events = deque()
        self.lock = Lock()

    def admit(self, visitor: str) -> bool:
        with self.lock:
            now = self.clock()
            while self.events and self.events[0][0] <= now - 86400:
                self.events.popleft()
            if len(self.events) >= 50 or sum(t > now - 60 for t, _ in self.events) >= 5:
                return False
            if sum(t > now - 600 and who == visitor for t, who in self.events) >= 3:
                return False
            self.events.append((now, visitor))
            return True
