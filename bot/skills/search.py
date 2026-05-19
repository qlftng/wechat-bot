"""联网搜索 —— Tavily + Serper 双源并行"""
import threading
import requests
from datetime import datetime
from config import TAVILY_API_KEY, SERPER_API_KEY
from bot.llm import call_deepseek

_tavily_client = None  # 延迟初始化，config 为空字符串时不初始化


def _tavily():
    """延迟加载 Tavily 客户端，API key 为空时不创建"""
    global _tavily_client
    if _tavily_client is None and TAVILY_API_KEY:
        from tavily import TavilyClient
        _tavily_client = TavilyClient(TAVILY_API_KEY)
    return _tavily_client


def _search_tavily(query: str) -> list:
    client = _tavily()
    if not client:
        print("  [Tavily] 未配置 API key，跳过")
        return []
    try:
        response = client.search(query=query, search_depth="basic", max_results=3, topic="news")
        snippets = []
        for r in response.get("results", []):
            content = r.get("content", "").strip()
            if content and not content.startswith("http"):
                snippets.append(content[:200])
        print(f"  [Tavily] {len(snippets)} 条")
        return snippets
    except Exception as e:
        print(f"  [Tavily] 失败: {e}")
        return []


def _search_serper(query: str) -> list:
    if not SERPER_API_KEY:
        print("  [Serper] 未配置 API key，跳过")
        return []
    try:
        r = requests.post(
            "https://google.serper.dev/search",
            headers={"X-API-KEY": SERPER_API_KEY, "Content-Type": "application/json"},
            json={"q": query, "num": 5},
            timeout=15
        )
        data     = r.json()
        snippets = []
        for item in data.get("organic", []):
            snippet = item.get("snippet", "").strip()
            if snippet:
                snippets.append(snippet[:200])
        print(f"  [Serper] {len(snippets)} 条")
        return snippets
    except Exception as e:
        print(f"  [Serper] 失败: {e}")
        return []


def multi_search(question: str) -> str:
    """双源并行搜索，合并去重后返回 context 字符串"""
    # 生成英文搜索词，LLM 失败时 fallback 到直接翻译问题
    current_year = datetime.now().year
    query_result = call_deepseek([
        {"role": "system", "content": f"Convert the user's question into a short English search query (3-6 words). Current year is {current_year}. For questions about 'latest' or 'recent' topics, append '{current_year}' to the query. Return only the query, nothing else."},
        {"role": "user", "content": question}
    ], temperature=0.1)

    if query_result and query_result.strip():
        query = query_result.strip()
    else:
        # LLM 失败时，尝试将原问题末尾附加年份作为 query
        fallback = f"{question.strip()} {current_year}"
        query = fallback[:80]
        print(f"🔍 [fallback] 搜索词生成失败，使用: {query}")

    print(f"🔍 搜索 query: {query}")

    results = {"tavily": [], "serper": []}

    def run_tavily():
        results["tavily"] = _search_tavily(query)

    def run_serper():
        results["serper"] = _search_serper(query)

    t1 = threading.Thread(target=run_tavily)
    t2 = threading.Thread(target=run_serper)
    t1.start(); t2.start()
    t1.join(); t2.join()

    all_snippets = results["tavily"] + results["serper"]
    seen, merged = set(), []
    for s in all_snippets:
        key = s[:50]
        if key not in seen:
            seen.add(key)
            merged.append(s)

    if not merged:
        print("🔍 双源均无结果")
        return ""

    print(f"🔍 合并后 {len(merged)} 条结果")
    return "【参考资料】\n" + "\n---\n".join(merged)
