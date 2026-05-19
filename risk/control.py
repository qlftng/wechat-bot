import time
from config import MAX_REPLIES_PER_MIN


class RiskControl:
    MAX_REPLY_PER_MIN = MAX_REPLIES_PER_MIN
    _reply_times: list = []

    @classmethod
    def can_reply(cls) -> bool:
        """滑动窗口，最近1分钟回复次数超限返回 False"""
        now = time.time()
        cutoff = now - 60
        cls._reply_times = [t for t in cls._reply_times if t > cutoff]
        return len(cls._reply_times) < cls.MAX_REPLY_PER_MIN

    @classmethod
    def record_reply(cls):
        cls._reply_times.append(time.time())
