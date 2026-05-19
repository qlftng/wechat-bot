"""意图分类 —— 只做分类，不执行"""
from bot.llm import call_deepseek
from config import TAVILY_API_KEY, SERPER_API_KEY


def _has_search_keys() -> bool:
    return bool(TAVILY_API_KEY and "你的" not in TAVILY_API_KEY) or \
           bool(SERPER_API_KEY and "你的" not in SERPER_API_KEY)


def route_intent(question: str) -> str:
    """返回: 总结 / 精华 / 早报 / 对话"""
    print(f"[INTENT] 开始意图分类: {question[:40]}")
    result = call_deepseek([
        {"role": "system", "content": """判断用户意图，只返回以下之一：
- 总结（用户想总结群聊内容、回顾讨论）
- 精华（用户想查看昨日/今日精华、群聊沉淀）
- 早报（用户想看今日早报、AI资讯）
- 对话（其他所有情况）"""},
        {"role": "user", "content": question}
    ], temperature=0.1)
    intent = (result or "对话").strip()
    print(f"🧭 意图: {intent}")
    return intent


def needs_search(question: str) -> bool:
    """判断是否需要联网搜索（无搜索密钥时直接返回 False）"""
    if not _has_search_keys():
        return False
    result = call_deepseek([
        {"role": "system", "content": """判断这个问题是否需要联网搜索才能回答准确。
需要联网的情况：
- 涉及具体模型名称、版本号（如 DeepSeek V4、GPT-5、Claude 4、Qwen 3）
- 涉及「最新」「最近」「现在」「今天」「多少」「参数」「上下文长度」「跑分」「benchmark」
- 涉及某产品/公司的具体能力、价格、发布时间
- 涉及行业动态、新闻事件
不需要联网的情况：
- 纯概念解释（什么是transformer）
- 纯闲聊（你好、讲个笑话）
- 个人观点讨论（你觉得AI会取代人吗）
只回复 yes 或 no。"""},
        {"role": "user", "content": question}
    ], temperature=0.1)
    need = result and result.strip().lower().startswith("y")
    print(f"🧭 联网判断: {'需要' if need else '不需要'}")
    return need
