"""按 (发言人, 群) 维度存储的对话记忆，纯内存，重启清空"""
from config import CONTEXT_MAX_TURNS

# key = (sender, group) 元组，不同群的历史隔离
_chat_context: dict = {}   # {(sender, group): [{"role": "user"/"assistant", "content": str}]}


def get_context(sender: str, group: str = "") -> list:
    return _chat_context.get((sender, group), [])


def update_context(sender: str, question: str, reply: str, group: str = ""):
    ctx = _chat_context.get((sender, group), [])
    ctx.append({"role": "user",      "content": question})
    ctx.append({"role": "assistant", "content": reply})
    _chat_context[(sender, group)] = ctx[-(CONTEXT_MAX_TURNS * 2):]
