"""核心思考流程 —— System2 回路：先查记忆 → 再决策 → 后更新状态"""
from datetime import datetime, timedelta
from bot.llm import call_deepseek
from bot.context import get_context, update_context
from bot.intent import needs_search
from bot.persona import build_system_prompt
from bot.skills.search import multi_search
from config import TAVILY_API_KEY
from memory.store import load_profile, save_profile
from pipeline.summary import do_summary
from pipeline.digest import do_digest
from pipeline.news import fetch_ai_news, generate_ai_morning_news


# ==================== 层1：会话元数据（实时构建，用完即扔）====================

def _build_session_context() -> dict:
    now = datetime.now()
    return {
        "current_time": now.strftime("%H:%M"),
        "is_weekend":   now.weekday() >= 5,
        "is_night":     now.hour >= 23 or now.hour < 7,
    }


# ==================== 层2+3：查记忆（精确读取，不模糊检索）====================

def _query_memory(profile: dict, question: str, sender: str) -> dict:
    return {
        "bot_state":      profile.get("bot_state", {}),
        "recent_summary": profile.get("recent_summary", ""),
        "sender_style":   _get_sender_style(profile, sender),
        "active_rules":   profile["prompt_rules"]["rules"],
        # 层4：程序性记忆注入 system prompt
        "active_skills":  _get_active_skills(profile),
    }


def _get_active_skills(profile: dict) -> list:
    """只返回 validated_times ≥ 2 的技能，低于阈值的不注入（经验不足）"""
    return [
        s for s in profile.get("learned_skills", [])
        if s.get("validated_times", 0) >= 2
    ]


def _get_sender_style(profile: dict, sender: str) -> str:
    cutoff = (datetime.now() - timedelta(days=30)).strftime("%Y-%m-%d")
    recent = [
        r for r in profile["reply_logs"]
        if r.get("sender") == sender
        and r.get("valid_from", "") >= cutoff
    ]
    if not recent:
        return "未知"
    followed = sum(1 for r in recent if r.get("followed_up"))
    return "活跃互动" if followed / len(recent) > 0.5 else "被动响应"


# ==================== 程序性记忆筛选 ====================

def _get_active_skills(profile: dict) -> list:
    """只返回 validated_times ≥ 2 的技能，按验证次数降序。

    低于阈值的不注入 system prompt（经验不足的技能不强制执行）。
    """
    skills = [
        s for s in profile.get("learned_skills", [])
        if s.get("validated_times", 0) >= 2
    ]
    return sorted(skills, key=lambda x: x.get("validated_times", 1), reverse=True)


# ==================== bot_state 覆写 ====================

def _update_bot_state(profile: dict, question: str, reply: str):
    profile["bot_state"].update({
        "last_topic":       question[:20],
        "last_reply_style": "搜索型" if "参考资料" in reply else "直接回答型",
        "current_depth":    profile["bot_state"].get("current_depth", 0) + 1,
    })
    save_profile(profile)


# ==================== 对话主入口 ====================

def do_chat_with_search(question: str, group: str, sender: str = "") -> str:
    profile = load_profile()

    # System2 回路：先停下来查记忆，再决策
    session_ctx = _build_session_context()              # 层1：环境
    memory      = _query_memory(profile, question, sender)  # 层2+3+4：状态+程序性记忆

    # 近期回复（防重复）
    recent_logs = [
        r for r in profile["reply_logs"][-30:]
        if r.get("group") == group
    ]
    recent_text = ""
    if recent_logs:
        recent_text = "\n".join(
            f"- 曾回复过：{r['reply'][:60]}"
            for r in recent_logs[-5:]
        )

    system = build_system_prompt(memory, session_ctx)
    if recent_text:
        system += f"""

【近期已说过的内容，本次回复必须有所不同】
{recent_text}
避免使用相同的句式结构和表达方式。"""

    ctx = get_context(sender, group)

    context_summary = ""
    if ctx:
        context_summary = "\n".join(
            f"{'用户' if m['role'] == 'user' else '你'}: {m['content'][:80]}"
            for m in ctx[-6:]
        )

    need_search_question = question
    if context_summary:
        need_search_question = f"[对话背景]\n{context_summary}\n[当前问题]\n{question}"

    search_context = ""
    if needs_search(need_search_question):
        search_context = multi_search(need_search_question)

    messages = [{"role": "system", "content": system}]
    messages.extend(ctx)

    user_content = question
    if search_context:
        user_content += f"\n\n{search_context}"
        user_content += "\n\n严格要求：必须基于以上参考资料回答，不得使用资料以外的信息，不得凭记忆回答。如果资料里没有明确答案，直接说「这个我没搜到准确信息」，不要编造。用自然的群聊语气说出来，不要说「根据资料」。"

    messages.append({"role": "user", "content": user_content})

    result = call_deepseek(messages)
    reply  = result or "（机器人开小差了）"

    update_context(sender, question, reply, group)
    _update_bot_state(profile, question, reply)

    return reply


# ==================== 意图分流 ====================

def brain_reply(intent: str, question: str, group: str, sender: str = "") -> str:
    """统一入口：dispatch.py 调这个，按意图分流"""
    if "总结" in intent:
        return do_summary(group)
    elif "精华" in intent:
        return do_digest(question)
    elif "早报" in intent:
        has_tavily = TAVILY_API_KEY and "你的" not in TAVILY_API_KEY
        if not has_tavily:
            return "早报功能需要配置 Tavily API 密钥，请在 config.py 中填入 TAVILY_API_KEY"
        raw    = fetch_ai_news()
        result = generate_ai_morning_news(raw)
        today  = datetime.now().strftime("%m月%d日")
        return f"🌅 {today} AI 早报\n{'='*20}\n{result}\n{'='*20}\n💡 每日8点准时推送" if result else "早报生成失败，稍后再试"
    else:
        return do_chat_with_search(question, group, sender=sender)
