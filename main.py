"""WeChat Bot 启动入口"""
import os
import threading
from wx4py import AsyncCallbackHandler
from config import LISTEN_GROUPS, DATA_FILE, PROFILE_FILE, SEEN_FILE, DIGEST_DIR
from wechat.client import create_client, make_send_func
from wechat.guardian import window_guardian
from wechat.patches import apply_patches
from schedule.digest import start_digest_scheduler
from schedule.news import start_morning_news_scheduler
from schedule.report import check_weekly_report, start_weekly_report_scheduler
from bot.dispatch import handle_message


def _patch_listener_creation(wx, group):
    """Monkey-patch WeChatGroupListener.__init__，修复 ListControl 复用问题"""
    from wx4py.features.messaging import listener as L

    orig_init = L.WeChatGroupListener.__init__

    def patched_init(self, *args, **kwargs):
        orig_init(self, *args, **kwargs)

        # 核心修复：patch _poll_session
        #   每次轮询重新定位 ListControl（session.msg_list 会被微信复用）
        #   通过 automation_id 区分群聊/私人聊
        orig_poll = L.WeChatGroupListener._poll_session

        def patched_poll(self_anon, session):
            from wx4py.core import uiautomation as uia
            try:
                root = uia.ControlFromHandle(session.hwnd)
                msg_list = root.ListControl(AutomationId="chat_message_list")
                if not msg_list.Exists(maxSearchSeconds=0.5):
                    return
                session.msg_list = msg_list
            except Exception:
                return
            orig_poll(self_anon, session)

        L.WeChatGroupListener._poll_session = patched_poll

    L.WeChatGroupListener.__init__ = patched_init


print("🤖 机器人启动中...")
print(f"📌 监听群：{LISTEN_GROUPS}")
print(f"📌 Skills：总结 / 联网搜索 / 对话 / 每日精华")
print(f"🛡️ 风控：频率限制 / 三层消息筛选")
print(f"🛡️ 守护：自动维持群聊窗口，防止私聊污染")
print(f"🧠 自学习：群风格 / 案例分析 / 规则迭代 / 周报")
print(f"📦 精华沉淀：每日 0 点自动处理，存入 {os.path.abspath(DIGEST_DIR)}/")
print(f"💾 数据：{os.path.abspath('wechat_data.db')} (SQLite)")
print(f"🧠 大脑：{os.path.abspath(PROFILE_FILE)}")
print(f"🔑 去重：{os.path.abspath(SEEN_FILE)}")
print("按 Ctrl+C 退出\n")

apply_patches()

with create_client() as wx:
    group = LISTEN_GROUPS[0]

    # 窗口守护
    threading.Thread(
        target=window_guardian,
        args=(group, wx),
        daemon=True
    ).start()

    # 精华沉淀调度器
    start_digest_scheduler(group)

    # AI 早报调度器
    start_morning_news_scheduler(group, lambda: make_send_func(wx))

    # 周报调度器（启动时立即检查一次）
    check_weekly_report(make_send_func(wx))
    start_weekly_report_scheduler(lambda: make_send_func(wx))

    # monkey-patch：修复 ListControl 复用问题
    _patch_listener_creation(wx, group)

    # 消息循环（阻塞）
    wx.process_groups(
        LISTEN_GROUPS,
        [AsyncCallbackHandler(handle_message, auto_reply=True)],
        block=True,
    )
