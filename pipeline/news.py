"""AI 早报 —— Tavily 搜索 + LLM 整理（纯逻辑，调度在 schedule/）"""
import time
from datetime import datetime
from config import TAVILY_API_KEY
from bot.llm import call_deepseek

_tavily = None


def _get_tavily():
    global _tavily
    if _tavily is None and TAVILY_API_KEY and "你的" not in TAVILY_API_KEY:
        from tavily import TavilyClient
        _tavily = TavilyClient(TAVILY_API_KEY)
    return _tavily

_AI_NEWS_QUERIES = [
    ("行业动态", "AI company funding product launch policy announcement 2026"),
    ("模型进展", "LLM new model release benchmark performance arxiv 2026"),
    ("工具更新", "AI tool product update version release changelog features 2026"),
    ("个人成长", "AI learning roadmap university student career skills guide 2026"),
]


def fetch_ai_news() -> list:
    tavily = _get_tavily()
    if not tavily:
        print("  [早报] Tavily API key 未配置，跳过联网搜索")
        return []
    all_results = []
    for category, query in _AI_NEWS_QUERIES:
        try:
            resp    = tavily.search(query=query, search_depth="basic", max_results=3)
            results = resp.get("results", [])
            for r in results:
                all_results.append({
                    "category": category,
                    "title":    r.get("title", "").strip(),
                    "content":  r.get("content", "").strip()[:300],
                    "url":      r.get("url", "").strip(),
                })
            print(f"  [早报] {category} 搜索到 {len(results)} 条")
        except Exception as e:
            print(f"  [早报] {category} 搜索失败: {e}")
        time.sleep(0.5)
    return all_results


def generate_ai_morning_news(raw: list) -> str:
    if not raw:
        return None

    snippets = "\n\n".join(
        f"[{r['category']}] {r['title']}\n{r['content']}\n来源: {r['url']}"
        for r in raw
    )

    result = call_deepseek([
        {"role": "system", "content": "你是 AI 行业早报编辑，擅长从一手资讯中提炼高密度、可验证的信息，语言简洁有料。"},
        {"role": "user", "content": f"""根据以下资讯，整理今日 AI 早报。

【分布要求】
共 10 条：行业动态2条、模型进展3条、工具更新2条、个人成长3条

【每条格式】
序号. 标题（15字以内）｜一句话摘要（40字以内，必须包含具体名称/数据/版本号）｜来源链接

【各分类质量标准，不达标宁可空缺】
- 行业动态：只接受官方公告或 TechCrunch / Reuters / The Verge 级别媒体，不接受 UGC
- 模型进展：必须包含模型名称 + 具体 benchmark 或能力描述，不接受二创解读内容
- 工具更新：必须包含产品名称 + 具体版本号或功能点，不接受标题党和"X个神器"类内容
- 个人成长：只接受有具体方法论的内容，不接受经验帖、抖音/知乎泛泛建议

【严格禁止】
- 不可编造链接
- 不可接受知乎专栏、抖音、博客园、CSDN 作为信息源
- 不可使用"突破""颠覆""离谱"等模糊表述
- 宁可少于10条也不降低质量标准

参考资讯：
{snippets}

按以下格式输出，不要多余文字：
【行业动态】
1. 标题｜摘要｜链接
2. 标题｜摘要｜链接

【模型进展】
3. 标题｜摘要｜链接
4. 标题｜摘要｜链接
5. 标题｜摘要｜链接

【工具更新】
6. 标题｜摘要｜链接
7. 标题｜摘要｜链接

【个人成长】
8. 标题｜摘要｜链接
9. 标题｜摘要｜链接
10. 标题｜摘要｜链接"""}
    ], temperature=0.5)

    return result
