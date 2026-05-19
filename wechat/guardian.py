"""窗口守护 —— 用 uiautomation 检测群聊/私聊，偏离自动切回"""
import time
import pythoncom
from wx4py.core import uiautomation as uia
from wx4py.features.messaging import listener as L
from config import GUARDIAN_INTERVAL


def _find_wechat_main():
    """在 UIA 树中搜索微信主窗口（mmui::MainWindow, 尺寸>300x300），返回 (Control, hwnd) 或 None"""
    desktop = uia.GetRootControl()

    def search(ctrl, depth=0):
        if depth > 2:
            return None
        try:
            if ctrl.Name == "Weixin" and ctrl.ClassName == "mmui::MainWindow":
                rect = ctrl.BoundingRectangle
                if rect.width() > 300 and rect.height() > 300:
                    return ctrl
        except Exception:
            pass
        try:
            for child in ctrl.GetChildren():
                result = search(child, depth + 1)
                if result:
                    return result
        except Exception:
            pass
        return None

    return search(desktop)


def window_guardian(group_name: str, wx_client):
    """后台守护线程：检测消息列表 AutomationId，私聊模式自动切回目标群"""
    pythoncom.CoInitialize()

    print(f"[Guardian] 守护启动，目标群：{group_name}")
    time.sleep(GUARDIAN_INTERVAL)

    while True:
        try:
            main_ctrl = _find_wechat_main()
            if main_ctrl is None:
                time.sleep(GUARDIAN_INTERVAL)
                continue

            hwnd = main_ctrl.NativeWindowHandle
            root = uia.ControlFromHandle(hwnd)
            msg_list = L._find_message_list(root)

            if msg_list is None:
                time.sleep(GUARDIAN_INTERVAL)
                continue

            if msg_list.AutomationId == "private_message_list":
                print(f"[Guardian] 检测到私聊，切回「{group_name}」")
                wx_client.chat_window.open_chat(group_name, target_type="group")
                time.sleep(2)

        except Exception as e:
            print(f"[Guardian] 异常: {e}")

        time.sleep(GUARDIAN_INTERVAL)
