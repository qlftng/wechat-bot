"""数据结构定义与默认值工厂

底层存储：SQLite (wechat_data.db)
  - messages  → messages 表（id, msg_id, time, group_name, sender, content, chunk_id）
  - chunks    → chunks 表（id, group_name, topic, time_start, time_end, message_ids/json, keywords/json）
  - summaries → summaries 表（id, chunk_id, group_name, time, content）

profile.json 四层架构：
  层1：会话元数据 — 每次消息实时构建，不持久化
  层2：结构化档案卡 — 覆写型，精确读取（group_style / bot_state）
  层3：近期对话摘要 — 静态注入，每次 do_summary 后更新
  层4：程序性记忆 — 学出来的 skill 模板（learned_skills）
  附：reply_logs — 只追加双时态账本（profile.json 内）

digests/YYYY-MM-DD.json：精华数据（结构固定、量小，保持 JSON）
profile.json：用户画像（数据量小，保持 JSON）
seen_msgs.json：去重集合（已有截断逻辑，保持 JSON）
"""

from datetime import datetime


def default_chat_data() -> dict:
    return {"messages": [], "chunks": [], "summaries": []}


# ==================== profile.json 默认值 ====================

def default_profile() -> dict:
    return {
        # ── 层2：结构化档案卡（覆写型）──
        "group_style": {
            "communication_style": "未知",
            "sentence_length":     "未知",
            "humor_type":          "未知",
            "formality":           "未知",
            "response_pattern":    "未知",
            "taboo":               "未知",
            "last_updated":        None
        },
        "bot_state": {
            "last_topic":          None,
            "last_reply_style":    None,
            "current_depth":       0,
            "last_active_sender":  None
        },

        # ── 层3：近期对话摘要（静态注入）──
        "recent_summary": "",

        # ── 层4：程序性记忆（学出来的 skill 模板）──
        "learned_skills": [],

        # ── 附：双时态回复账本（只追加）──
        "reply_logs": [],
        "prompt_rules": {
            "version":          1,
            "last_updated":     None,
            "rules": [
                "回复控制在100字以内",
                "语气轻松友好，不要太正式"
            ],
            "deprecated_rules": []
        },
        "weekly_report": {
            "last_report_at": None,
            "reports": []
        }
    }


# ==================== 工厂函数 ====================

def default_reply_log(group: str, question: str, intent: str, reply: str, sender: str = "") -> dict:
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    return {
        "group":        group,
        "sender":       sender,
        "question":     question,
        "intent":       intent,
        "reply":        reply,
        "valid_from":   now,
        "recorded_at":  now,
        "followed_up":  False,
        "silence_after": False
    }


def default_learned_skill(name: str, trigger: str, pattern: str) -> dict:
    return {
        "skill_name":      name,
        "trigger":         trigger,
        "pattern":         pattern,
        "validated_times": 1,
        "last_success":    datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    }


def default_digest(date_str: str) -> dict:
    return {
        "date":         date_str,
        "items":        [],
        "generated_at": None
    }
