"""每日精华沉淀 —— 四层过滤管道（纯逻辑，调度在 schedule/）"""
import json
import re
import time
from datetime import datetime, timedelta
from bot.llm import call_deepseek
from memory.store import load_data, load_digest, save_digest

# ---------- 第一层：消息量过滤 ----------

_EMOJI_ONLY = re.compile(
    r'^[\U0001F300-\U0001FFFF☀-⛿✀-➿\s]+$'
)


def _digest_layer1(messages: list) -> list:
    filtered = []
    for m in messages:
        content = m.get("content", "").strip()
        if len(content) < 20:
            continue
        if _EMOJI_ONLY.match(content):
            continue
        filtered.append(m)

    result     = []
    user_burst = {}
    for m in filtered:
        sender = m.get("sender", "")
        try:
            t = datetime.strptime(m["time"], "%Y-%m-%d %H:%M:%S").timestamp()
        except Exception:
            t = 0
        burst  = [ts for ts in user_burst.get(sender, []) if t - ts <= 60]
        burst.append(t)
        user_burst[sender] = burst
        if len(burst) >= 3:
            if result and result[-1].get("sender") == sender:
                result[-1] = m
            else:
                result.append(m)
        else:
            result.append(m)

    print(f"  [精华L1] {len(messages)} → {len(result)} 条")
    return result


# ---------- 第二层：关键词触发 ----------

_DIGEST_KEYWORDS = [
    "教程", "攻略", "步骤", "链接", "资源", "推荐", "避坑", "总结",
    "指南", "文档", "开源", "工具", "框架", "插件", "方案", "技巧",
    "怎么", "如何", "为什么", "求助", "报错", "失败", "不懂", "求推荐",
    "投票", "选哪个", "大家觉得", "建议", "哪个好", "对比",
]


def _digest_layer2(messages: list) -> list:
    result = [m for m in messages if any(kw in m.get("content", "") for kw in _DIGEST_KEYWORDS)]
    print(f"  [精华L2] → {len(result)} 条")
    return result


# ---------- 第三层：chunk 互动密度 ----------

def _digest_layer3(chunks: list, all_messages: list) -> list:
    msg_map = {m["id"]: m for m in all_messages}
    qualified = []
    for chunk in chunks:
        ids        = chunk.get("message_ids", [])
        chunk_msgs = [msg_map[i] for i in ids if i in msg_map]

        if len(chunk_msgs) < 5:
            continue
        if len({m.get("sender") for m in chunk_msgs}) < 3:
            continue

        times = []
        for m in chunk_msgs:
            try:
                times.append(datetime.strptime(m["time"], "%Y-%m-%d %H:%M:%S"))
            except Exception:
                pass
        if times and (max(times) - min(times)).total_seconds() < 600:
            continue

        qualified.append(chunk)

    print(f"  [精华L3] → {len(qualified)} 个 chunk 通过密度过滤")
    return qualified


# ---------- 第四层：LLM 语义摘要 ----------

def _digest_layer4(chunk: dict, all_messages: list) -> dict | None:
    msg_map  = {m["id"]: m for m in all_messages}
    contents = [
        f"[{msg_map[i]['sender']}]: {msg_map[i]['content']}"
        for i in chunk.get("message_ids", [])
        if i in msg_map
    ]
    if not contents:
        return None

    dialogue = "\n".join(contents[:30])
    result   = call_deepseek([
        {"role": "system", "content":
         "你是信息提炼助手。从群聊片段中提取有价值的信息，严格按 JSON 返回，不要多余文字。"},
        {"role": "user", "content": f"""分析这段群聊，提取有价值的信息：

{dialogue}

JSON 格式：
{{
  "topic": "一句话说明这段在讨论什么",
  "key_point": "核心结论或观点（50字以内）",
  "who_raised": "谁提出了核心问题或观点",
  "resources": ["如有链接或资源名称填在这里，没有则空数组"],
  "value_score": 1到5的整数，1=一般，5=非常有价值
}}"""}
    ], temperature=0.3)

    if not result:
        return None
    try:
        clean = result.strip().replace("```json", "").replace("```", "").strip()
        item  = json.loads(clean)
        item["chunk_id"]   = chunk["id"]
        item["time_start"] = chunk.get("time_start", "")
        item["time_end"]   = chunk.get("time_end", "")
        return item
    except Exception as e:
        print(f"  [精华L4] 解析失败: {e}")
        return None


# ---------- 主入口 ----------

def run_daily_digest(group: str):
    yesterday = (datetime.now() - timedelta(days=1)).strftime("%Y-%m-%d")
    print(f"\n📦 [{group}] 开始每日精华沉淀（处理 {yesterday} 的数据）")

    data     = load_data()
    messages = data.get("messages", [])
    chunks   = data.get("chunks",   [])

    day_chunks = [
        c for c in chunks
        if c.get("group") == group
        and c.get("time_start", "").startswith(yesterday)
    ]
    day_msg_ids = {mid for c in day_chunks for mid in c.get("message_ids", [])}
    day_messages = [m for m in messages if m["id"] in day_msg_ids]

    print(f"  原始：{len(day_chunks)} 个 chunk，{len(day_messages)} 条消息")

    if not day_messages:
        print("  今日无消息，跳过")
        _save_empty_digest(yesterday, group)
        return

    l1       = _digest_layer1(day_messages)
    l2       = _digest_layer2(l1)
    l2_ids   = {m["id"] for m in l2}
    l2_chunks = [c for c in day_chunks if any(mid in l2_ids for mid in c.get("message_ids", []))]
    l3_chunks = _digest_layer3(l2_chunks, day_messages)

    if not l3_chunks:
        print("  无内容通过密度过滤，今日无精华")
        _save_empty_digest(yesterday, group)
        return

    items = []
    for chunk in l3_chunks:
        item = _digest_layer4(chunk, day_messages)
        if item and item.get("value_score", 0) >= 3:
            items.append(item)
        time.sleep(0.5)

    items.sort(key=lambda x: x.get("value_score", 0), reverse=True)

    digest = {
        "date":         yesterday,
        "group":        group,
        "generated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "total_chunks": len(day_chunks),
        "filtered_to":  len(items),
        "items":        items,
    }
    save_digest(digest, yesterday)
    print(f"✅ 精华沉淀完成：{len(items)} 条 → digests/{yesterday}.json")


def _save_empty_digest(date_str: str, group: str):
    save_digest({
        "date":         date_str,
        "group":        group,
        "generated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "total_chunks": 0,
        "filtered_to":  0,
        "items":        [],
    }, date_str)


# ---------- 查询接口（@机器人 触发）----------

def do_digest(question: str = "") -> str:
    today    = datetime.now()
    date_str = None

    if "前天" in question:
        date_str = (today - timedelta(days=2)).strftime("%Y-%m-%d")
    elif "昨天" in question or "昨日" in question:
        date_str = (today - timedelta(days=1)).strftime("%Y-%m-%d")
    else:
        m = re.search(r'(\d{1,2})月(\d{1,2})日', question)
        if m:
            month, day = int(m.group(1)), int(m.group(2))
            date_str = f"{today.year}-{month:02d}-{day:02d}"
        else:
            m2 = re.search(r'(\d{1,2})日', question)
            if m2:
                day  = int(m2.group(1))
                date_str = today.replace(day=day).strftime("%Y-%m-%d")
            else:
                m3 = re.search(r'(\d{4}-\d{2}-\d{2})', question)
                if m3:
                    date_str = m3.group(1)

    if not date_str:
        date_str = (today - timedelta(days=1)).strftime("%Y-%m-%d")

    digest = load_digest(date_str)
    items  = digest.get("items", [])

    if not items:
        return f"📦 {date_str} 暂无精华记录，可能当天讨论量不够或还未生成～"

    lines = [f"📦 {date_str} 群聊精华（共 {len(items)} 条）\n"]
    for i, item in enumerate(items, 1):
        resources = "、".join(item.get("resources", [])) or "无"
        lines.append(
            f"{'='*18}\n"
            f"【{i}】{item.get('topic', '')}\n"
            f"💬 {item.get('key_point', '')}\n"
            f"👤 {item.get('who_raised', '')}\n"
            f"🔗 资源：{resources}"
        )
    return "\n".join(lines)
