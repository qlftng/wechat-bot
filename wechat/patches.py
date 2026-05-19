"""wx4py 运行时猴子补丁"""
import time
from wx4py.features.messaging import listener as L
from wx4py.features.chat import ChatWindow


def _patched_ensure_subwindow(self, group: str, chat_already_open: bool = False) -> int:
    main_hwnd = self.client.window.hwnd
    hwnd = L._find_window_by_title(group, exclude_hwnd=main_hwnd)
    if hwnd:
        return hwnd
    if not chat_already_open:
        if not self.client.chat_window.open_chat(group, target_type="group"):
            raise RuntimeError(f"打开群聊失败: {group}")
        time.sleep(1.0)
    return main_hwnd


def _patched_open_chat_once(self, target: str, target_type: str = 'contact') -> bool:
    from wx4py.core.exceptions import TargetNotFoundError

    def try_dropdown(query: str) -> object:
        try:
            results = self.search(query)
            for key, items in results.items():
                if "搜索网络" in key or "network" in key.lower():
                    continue
                for item in items:
                    name = getattr(item, "name", "")
                    if target in name or name in target:
                        return item
        except Exception as e:
            print(f"搜索异常: {e}")
        return None

    def click_result(result) -> bool:
        try:
            result.ctrl.Click(simulateMove=False)
            time.sleep(0.8)
            if self._get_chat_input():
                return True
        except Exception as e:
            print(f"点击失败: {e}")
        return False

    first_char = target[0]
    print(f"🔎 搜索「{first_char}」")
    result = try_dropdown(first_char)
    if result:
        print(f"✅ 找到目标，点击")
        if click_result(result):
            return True

    print(f"🔎 搜索整句「{target}」")
    result = try_dropdown(target)
    if result:
        print(f"✅ 整句找到目标，点击")
        if click_result(result):
            return True

    print(f"❌ 搜索失败：{target}")
    raise TargetNotFoundError(f"'{target}' 搜索失败")


def apply_patches():
    """在 main.py 启动时调用一次"""
    L.WeChatGroupListener._ensure_subwindow = _patched_ensure_subwindow
    ChatWindow._open_chat_once = _patched_open_chat_once
    print("[patches] wx4py monkey-patches applied")
