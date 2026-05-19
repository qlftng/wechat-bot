"""消息输入门禁 —— 三层校验 + 去重 + 黑名单"""
import re
import threading
from pywinauto import Application

# ==================== 黑名单 ====================

_BLACKLIST_PATTERNS = [
    re.compile(r'^\d{1,2}:\d{2}$'),
    re.compile(r'^\d{4}-\d{2}-\d{2}'),
    re.compile(r'^微信团队'),
    re.compile(r'^文件\n'),
    re.compile(r'进度: \d+%'),
    re.compile(r'^\[.+\]$'),
    re.compile(r'^对方正在输入'),
    re.compile(r'邀请.*加入群聊'),
    re.compile(r'撤回了一条消息'),
    re.compile(r'你撤回了一条消息'),
]

# 机器人自身消息前缀，避免把回复当新消息收集
_BOT_REPLY_PREFIXES = ("📝", "🔍", "📊", "💡", "📦", "消息还太少", "你好呀～", "（机器人", "有什么可以帮")


def is_blacklisted(text: str) -> bool:
    for pattern in _BLACKLIST_PATTERNS:
        if pattern.search(text):
            return True
    return False


def is_bot_reply(content: str) -> bool:
    return any(content.startswith(p) for p in _BOT_REPLY_PREFIXES)


# ==================== 来源校验 ====================

_verify_result: bool = True  # 跨线程共享结果
_verify_timed_out: bool = False  # 是否超时


def _verify_uia_target(group_name: str):
    """后台线程执行的 UIA 校验逻辑，无超时保证"""
    global _verify_result
    _verify_result = False
    try:
        app = Application(backend='uia').connect(
            class_name='mmui::MainWindow', timeout=2
        )
        win = app.top_window()
        root_rect = win.rectangle()

        if root_rect.width() < 10 or root_rect.height() < 10:
            _verify_result = True
            return

        for ctrl in win.descendants(control_type='Text'):
            try:
                rect = ctrl.rectangle()
                if rect.top < root_rect.top + 80:
                    title = ctrl.window_text().strip()
                    if group_name in title:
                        _verify_result = True
                        return
            except Exception:
                pass
    except Exception:
        _verify_result = True


def verify_message_source(group_name: str) -> bool:
    """检查微信标题栏是否聚焦目标群，带 3 秒硬超时保护"""
    print(f"[UIA] verify_message_source 被调用，group={group_name}")
    global _verify_result
    _verify_result = False

    t = threading.Thread(target=_verify_uia_target, args=(group_name,), daemon=True)
    t.start()
    t.join(timeout=3)

    if t.is_alive():
        print("[UIA] 线程超时（3s），跳过来源校验")
        _verify_timed_out = True
        _verify_result = True  # 超时默认放行

    print(f"[UIA] 校验结果: {_verify_result}")
    return _verify_result


# ==================== 几何校验 ====================

def verify_geometry(content: str) -> bool:
    if not content or len(content.strip()) < 1:
        return False
    if len(content) > 500:
        return False
    return True


# ==================== 组合 ====================

def three_layer_filter(group_name: str, content: str) -> bool:
    print(f"[FILTER] 三层过滤开始: group={group_name}")
    if not verify_message_source(group_name):
        print(f"🚫 来源校验拦截: {content[:20]}")
        return False
    print(f"[FILTER] 来源校验通过")
    if not verify_geometry(content):
        print(f"🚫 几何过滤拦截: {content[:20]}")
        return False
    print(f"[FILTER] 几何校验通过")
    if is_blacklisted(content):
        print(f"🚫 黑名单拦截: {content[:20]}")
        return False
    print(f"[FILTER] 黑名单通过，三层全部通过")
    return True
