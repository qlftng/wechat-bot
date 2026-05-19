"""WeChat 客户端管理"""
from wx4py import WeChatClient
from config import LISTEN_GROUPS


def create_client() -> WeChatClient:
    """初始化 wx4py 连接，返回上下文管理器"""
    return WeChatClient(auto_connect=True)


def make_send_func(wx: WeChatClient):
    """返回 send(text) 函数，供 schedule/ 和 bot/ 调用"""
    group = LISTEN_GROUPS[0]
    def send(text: str):
        wx.chat_window.send_to(group, text, target_type="group")
    return send
