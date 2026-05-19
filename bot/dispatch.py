"""消息调度中心 —— handle_message 回调"""
import hashlib
import threading
from datetime import datetime
from config import BOT_NAME
from pipeline.filter import three_layer_filter, is_bot_reply
from risk.control import RiskControl
from bot.intent import route_intent
from bot.brain import brain_reply
from bot.persona import log_reply, mark_followup
from memory.store import load_seen, save_seen, append_message

_initial_seen = load_seen()
_seen_set = set(_initial_seen)
if len(_seen_set) > 1000:
    _trimmed = list(_seen_set)[-1000:]
    _seen_set = set(_trimmed)


def make_msg_key(content: str) -> str:
    return hashlib.md5(content.encode()).hexdigest()


def add_message(group: str, content: str, sender: str = ""):
    """增量写入单条消息到 SQLite（不再全量读写）"""
    print(f"[ADD_MSG] 进入 add_message")
    if is_bot_reply(content):
        print(f"🤖 过滤机器人自身消息: {content[:20]}")
        return
    print(f"[ADD_MSG] 通过 bot reply 过滤")
    if not three_layer_filter(group, content):
        print(f"[ADD_MSG] three_layer_filter 拦截")
        return
    print(f"[ADD_MSG] three_layer_filter 通过，追加消息")
    append_message(
        time=datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        group=group,
        sender=sender,
        content=content,
    )
    print(f"💾 [{group}] {content[:40]}")


def handle_message(event):
    group   = event.group
    content = event.content.strip()
    print(f"[DEBUG] 收到消息 | group={group} | content={content[:80]}")

    is_at_me = f"@{BOT_NAME}" in content
    # group_nickname 是机器人自己的群昵称，不是发送者；sender 仅用于 brain_reply/log_reply
    sender = getattr(event, "group_nickname", "") or group

    # ── 非 @ 消息：收集 + 去重 ──
    if not is_at_me:
        msg_key = make_msg_key(content)
        if msg_key in _seen_set:
            return None
        _seen_set.add(msg_key)
        threading.Thread(target=save_seen, args=(_seen_set,), daemon=True).start()
        add_message(group, content)  # sender 未知，由事件提供者后续补充
        return None

    # ── @ 消息：先写入 DB，再处理 ──
    add_message(group, content)  # sender 未知

    question = content.replace(f"@{BOT_NAME}", "").replace(" ", "").strip()
    mark_followup(group)

    print(f"[DISPATCH] @消息分支，question 清理后: {repr(question)}")

    if not question or any(kw in question for kw in ["你是谁", "介绍", "自我介绍", "你好"]):
        return "大家好呀～我是曲墨墨，咱群的小精灵，平时在潜水睡觉，@ 我就能叫醒我！有啥问题尽管问，俺尽力回答🦞"

    print(f"📨 [{group}] {question}")

    print(f"[DISPATCH] 通过 mark_followup，RiskControl 检查")
    if not RiskControl.can_reply():
        print(f"⚠️ [{group}] 频率限制（消息已记录）")
        return None

    print(f"[DISPATCH] RiskControl 通过，调用 route_intent")

    intent = route_intent(question)
    reply  = brain_reply(intent, question, group, sender=sender)

    RiskControl.record_reply()
    threading.Thread(
        target=log_reply,
        args=(group, question, intent, reply, sender),
        daemon=True
    ).start()

    return reply
