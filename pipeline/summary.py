"""实时话题总结 —— @机器人触发，识别话题边界并归档"""
import json
import threading
from datetime import datetime
from bot.llm import call_deepseek
from bot.persona import update_group_style
from memory.store import (
    load_data, upsert_chunk, upsert_summary,
    update_message_chunk_id, load_profile, save_profile,
)


def get_unsummarized_messages(data: dict, group: str) -> list:
    return [
        m for m in data["messages"]
        if m["group"] == group and m["chunk_id"] is None
    ]


def apply_summary_result(data: dict, group: str, topics: list):
    """增量写入：每个 topic upsert 一个 chunk + summary，标记消息归属"""
    for topic in topics:
        topic_msg_ids = topic.get("message_ids", [])
        topic_msgs = [m for m in data["messages"] if m["id"] in topic_msg_ids]
        time_start = topic_msgs[0]["time"]  if topic_msgs else ""
        time_end   = topic_msgs[-1]["time"] if topic_msgs else ""

        chunk_id = upsert_chunk(
            group=group,
            topic=topic.get("topic", "未命名话题"),
            time_start=time_start,
            time_end=time_end,
            message_ids=topic_msg_ids,
            keywords=topic.get("keywords", []),
        )

        upsert_summary(
            chunk_id=chunk_id,
            group=group,
            time=datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            content=topic.get("summary", ""),
        )

        for msg_id in topic_msg_ids:
            update_message_chunk_id(msg_id, chunk_id)


def do_summary(group: str) -> str:
    data = load_data()
    msgs = get_unsummarized_messages(data, group)
    if len(msgs) < 5:
        return f"消息还太少（当前 {len(msgs)} 条），多聊一会儿再总结吧！"

    # 预过滤灌水消息 — 长度短、纯社交寒暄、无信息量
    _greeting_words = {"早", "早啊", "早呀", "晚安", "睡了", "好的", "ok", "嗯", "1",
                       "收到", "test", "？", "。。。", "...", "吃了吗", "在吗",
                       "有人吗", "冒个泡", "哈哈哈", "哈哈哈哈哈哈", "笑死我了",
                       "好无聊", "在干嘛呢", "周五快乐", "周末愉快"}
    def _is_noise(msg):
        content = msg["content"].strip()
        if len(content) <= 3:
            return True
        if content in _greeting_words:
            return True
        # 纯社交寒暄：没有实质动词/名词
        if content.startswith(("[链接]", "[图片]", "[语音]", "[小程序]",
                               "转发：", "帮我砍", "这个红包", "[链接] ")):
            return True
        return False

    valid_msgs = [m for m in msgs if not _is_noise(m)]
    noise_count = len(msgs) - len(valid_msgs)
    print(f"[Summary] 预过滤: {len(msgs)} → {len(valid_msgs)} (过滤 {noise_count} 条)")

    if len(valid_msgs) < 5:
        return f"最近消息以闲聊为主（有效消息仅 {len(valid_msgs)} 条），暂无可总结的话题"

    history_text = "\n".join(
        f"[id:{m['id']}][{m['sender']}][{m['time']}] {m['content']}"
        for m in valid_msgs
    )
    result = call_deepseek([
        {"role": "system", "content": (
            "你是专业群聊内容分析助手。你的任务是：从大量群聊消息中，只提取有实质讨论价值的独立话题，"
            "忽略碎片化闲聊、灌水、问候、广告、拼车、红包、砍价等无意义内容。"
            "规则：1）一个话题必须至少3人参与且有信息交换 2）不要把无关消息强行归入话题 "
            "3）如果消息都是闲聊，返回空 topics 数组 4）摘要要包含讨论的起因、不同观点、结论或资源推荐"
        )},
        {"role": "user", "content": f"""请分析以下 {len(valid_msgs)} 条群聊消息（已过滤 {noise_count} 条灌水消息），
只提取有实质讨论价值的独立话题。每个话题摘要需包含：起因 → 各方观点 → 达成结论或输出的资源。

若大部分为碎片化闲聊、无明确讨论主线，请直接返回空 topics 数组。

聊天记录：
{history_text}

严格按 JSON 返回（无 markdown 包裹）：
{{
  "topics": [
    {{
      "topic": "话题名（15字以内）",
      "keywords": ["关键词1","关键词2","关键词3"],
      "participants": ["参与者1","参与者2"],
      "message_ids": [1,2,3],
      "summary": "讨论起因→各方观点→结论/资源（200字以内）"
    }}
  ]
}}"""}
    ], temperature=0.5)

    if not result:
        return "总结失败，请稍后重试"
    try:
        clean  = result.strip().replace("```json","").replace("```","").strip()
        topics = json.loads(clean).get("topics", [])
    except Exception as e:
        print(f"JSON解析失败: {e}")
        return "总结结果解析失败，请重试"

    if not topics:
        return "📝 最近消息以闲聊为主，暂未形成有价值的讨论话题。大家多聊点有深度的话题吧~"

    apply_summary_result(data, group, topics)
    _update_recent_summary(load_profile(), group, topics)
    threading.Thread(target=update_group_style, args=(group,), daemon=True).start()

    lines = [f"📝 本次从 {len(msgs)} 条消息中识别 {len(topics)} 个有价值话题（过滤 {noise_count} 条灌水）\n"]
    for i, topic in enumerate(topics, 1):
        kw_str = "、".join(topic.get("keywords", []))
        participants = "、".join(topic.get("participants", []))
        lines.append(
            f"{'='*20}\n"
            f"【话题{i}】{topic.get('topic','')}\n"
            f"👥 {participants}\n"
            f"🏷️ {kw_str}\n"
            f"📌 {topic.get('summary','')}"
        )
    lines.append(f"\n{'='*20}\n💡 已归档，下次总结从新消息开始")
    return "\n".join(lines)


def _update_recent_summary(profile: dict, group: str, topics: list):
    """把最新话题浓缩成前情提要，供 build_system_prompt 静态注入"""
    lines = [f"【{t['topic']}】{t['summary']}" for t in topics[:3]]
    profile["recent_summary"] = "、".join(lines)
    save_profile(profile)
    print(f"[Profile] recent_summary updated ({len(lines)} topics)")
