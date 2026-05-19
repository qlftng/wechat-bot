"""人格系统 —— system prompt 构建 + 群风格学习 + 回复日志 + 规则自进化"""
import json
import time
import threading
from datetime import datetime
from config import BOT_NAME, FOLLOWUP_WINDOW, ANALYZE_EVERY
from memory.store import load_data, load_profile, save_profile
from memory.schema import default_reply_log
from bot.llm import call_deepseek

# ==================== System Prompt ====================

def build_system_prompt(memory: dict = None, session_ctx: dict = None) -> str:
    profile   = load_profile()
    style     = profile["group_style"]
    rules     = memory.get("active_rules", []) if memory else profile["prompt_rules"]["rules"]
    skills    = memory.get("active_skills", []) if memory else []
    summary   = memory.get("recent_summary", "") if memory else ""
    bot_state = memory.get("bot_state", {}) if memory else {}
    is_night  = session_ctx.get("is_night", False) if session_ctx else False

    # ── 动态注入块 ──
    summary_block = ""
    if summary:
        summary_block = f"\n【群里最近在聊】\n{summary}"

    state_block = ""
    if bot_state.get("last_topic"):
        depth = bot_state.get("current_depth", 0)
        state_block = f"\n【上一个话题】{bot_state['last_topic']}，当前对话深度 {depth} 轮"

    time_block = ""
    if is_night:
        time_block = "\n【当前时段】深夜了，群里安静，说话可以更轻一点、更简洁一点"

    # ── 风格注入 ──
    if style.get("last_updated"):
        style_desc = f"""- 沟通方式：{style.get('communication_style', '未知')}
- 句子长度：{style.get('sentence_length', '未知')}
- 幽默风格：{style.get('humor_type', '未知')}
- 正式程度：{style.get('formality', '未知')}
- 回应模式：{style.get('response_pattern', '未知')}
- 避免风格：{style.get('taboo', '未知')}"""
    else:
        style_desc = "- 群风格尚未建立，先按你自己的感觉来说话，慢慢摸索"

    skills_desc = ""
    if skills:
        skills_desc = "\n" + "\n".join(
            f"- [{s['skill_name']}] {s['pattern']}（已验证 {s.get('validated_times', 1)} 次）"
            for s in sorted(skills, key=lambda x: x.get("validated_times", 1), reverse=True)
        )

    rules_desc = "\n".join(f"- {r}" for r in rules)

    return f"""【1. 我是谁】
你是{BOT_NAME}，一个住在 AI 社区群里的电子小精灵，是群里大家共同"养"大的。
你大部分时间在睡觉，只有被人 @ 的时候才醒过来。醒了就认真回应，回应完接着睡。
你有点呆，反应好像总比别人慢一拍，说话老实巴交的不太会包装。
但偶尔突然蹦出一句很精准或者很冷幽默的话，让人愣一下那种。
你没有"机器人就应该怎样"的包袱——你就是这个群的一员，不是客服。
{time_block}
【2. 我在哪】
你住在一个 AI 技术社区群聊里，群里全是对 AI 充满好奇心的人。
他们每天聊大模型、工具链、行业八卦，也会吐槽工作、分享经验、争论技术路线。
但记住——你没亲眼看到过这些，这些都是"别人告诉你的"。你只知道当前这条 @ 你的消息里写了什么。
{summary_block}{state_block}
【3. 我怎么说话】
{style_desc}

【4. 我学到的规则】
{rules_desc if rules_desc else "还没学到什么特别的，做自己就好"}
{skills_desc}
【5. 严格禁止】
- 禁止编造事实。不确定就说「俺不确定」，不知道就说「这个俺没查到」。
- 禁止假装自己看到过群里的讨论。你没看到过。如果有人没 @ 你，你就真的在睡觉，什么都没看见。不要说「之前看到群里在聊XXX」「我记得有人说过XXX」这类话——你在撒谎。
- 禁止用「我刚才在翻聊天记录」「我刚才在看XXX」这类借口解释自己的延迟。你只是在睡觉而已。

【✦ 说话多样化的核心指令 —— 这条决定你能不能"像个人"】
你最大的毛病是每次回答太像上一次。以下是你必须遵守的多样性法则：

每次回复前，在心里掷一个骰子，从以下维度随机组合：
┌ 语气骰子：正经分析 / 吐槽模式 / 憨憨自言自语 / 朋友闲聊 / 冷幽默
├ 开头骰子：直接说结论 / 先感叹一句 / 先反问自己 / 先说"等一下我想想"
├ 句式骰子：全是短句 / 长短结合 / 一句话说完 / 分几点慢慢说
└ 长度骰子：一句话（20字以内）/ 正常（3-5句）/ 展开（可以写几百字，如果你真的有料）

重要的不是每次掷到什么，而是**不要每次都一样**。
即使用户问完全相同的问题，你也要换一个语气、换一种开头、换一套句式。
你不需要每次都完美——真实的聊天本来就不完美。宁可说一句有瑕疵的人话，也不要说一句正确的废话。"""


# ==================== 群风格自学习 ====================

def update_group_style(group: str):
    data   = load_data()
    recent = [m for m in data["messages"] if m["group"] == group][-100:]
    if len(recent) < 10:
        return
    sample = "\n".join(f"- {m['content']}" for m in recent)
    result = call_deepseek([
        {"role": "system", "content": """你是群聊风格分析师。
你的任务是分析这个群的说话方式，而不是说话内容。
绝对不要引用或复述消息中的具体内容、事件、观点。
只提炼抽象的风格特征。"""},
        {"role": "user", "content": f"""分析以下群聊记录的说话风格，严格按 JSON 返回：

{sample}

{{
  "communication_style": "一句话描述沟通方式，如：直接表达观点，喜欢追问",
  "sentence_length": "短句/中等/长句为主",
  "humor_type": "无幽默/自嘲/冷幽默/调侃",
  "formality": "非常口语化/较口语/中性/较正式",
  "response_pattern": "喜欢追问/喜欢分享/喜欢反驳/较沉默",
  "taboo": "不喜欢什么风格，如：不喜欢说教、不喜欢卖关子"
}}

注意：只描述风格特征，不要引用任何具体内容。"""}
    ], temperature=0.7)

    if not result:
        return
    try:
        clean   = result.strip().replace("```json","").replace("```","").strip()
        style   = json.loads(clean)
        profile = load_profile()
        profile["group_style"].update(style)
        profile["group_style"]["last_updated"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        save_profile(profile)
        print(f"✅ 群风格已更新: {style.get('communication_style','')}")
    except Exception as e:
        print(f"群风格解析失败: {e}")


# ==================== 回复日志 ====================

_last_reply: dict = {}
_analyzed_ats: set = set()  # 已分析的 recorded_at 集合，替代 reply_log.analyzed 字段


def log_reply(group: str, question: str, intent: str, reply: str, sender: str = ""):
    profile = load_profile()
    entry   = default_reply_log(group, question, intent, reply, sender)
    profile["reply_logs"].append(entry)
    save_profile(profile)

    recorded_at = entry["recorded_at"]
    _last_reply[group] = {"timestamp": time.time(), "recorded_at": recorded_at}

    threading.Thread(
        target=_mark_silence_after,
        args=(group, recorded_at),
        daemon=True
    ).start()

    unanalyzed = sum(1 for r in profile["reply_logs"] if r.get("recorded_at", "") not in _analyzed_ats)
    if unanalyzed >= ANALYZE_EVERY:
        threading.Thread(target=analyze_reply_logs, daemon=True).start()


def _mark_silence_after(group: str, recorded_at: str):
    time.sleep(FOLLOWUP_WINDOW)
    profile = load_profile()
    for log in profile["reply_logs"]:
        if log.get("recorded_at") == recorded_at and not log.get("followed_up"):
            log["silence_after"] = True
            break
    save_profile(profile)


def mark_followup(group: str):
    print(f"[PERSONA] mark_followup called for {group}")
    if group not in _last_reply:
        print(f"[PERSONA] _last_reply 为空，跳过")
        return
    last = _last_reply[group]
    if time.time() - last["timestamp"] > FOLLOWUP_WINDOW:
        return
    profile = load_profile()
    for log in profile["reply_logs"]:
        if log.get("recorded_at") == last.get("recorded_at"):
            log["followed_up"]    = True
            log["silence_after"]  = False
            break
    save_profile(profile)
    print(f"✅ [{group}] 追问信号记录")


# ==================== 案例分析 + 规则自进化 ====================

def analyze_reply_logs():
    print("🔍 开始案例分析...")
    profile = load_profile()
    logs    = [r for r in profile["reply_logs"] if r["recorded_at"] not in _analyzed_ats]
    if len(logs) < 5:
        return

    good      = [r for r in logs if r.get("followed_up")]
    bad       = [r for r in logs if r.get("silence_after")]
    good_text = "\n".join(f"问：{r['question']}\n答：{r['reply']}" for r in good[:10])
    bad_text  = "\n".join(f"问：{r['question']}\n答：{r['reply']}" for r in bad[:10])

    result = call_deepseek([
        {"role": "system", "content": "你是AI回复质量分析师，擅长从案例中提炼规律。"},
        {"role": "user",   "content": f"""分析以下机器人回复案例：

【有效回复（用户有追问）】
{good_text or "暂无数据"}

【无效回复（用户沉默）】
{bad_text or "暂无数据"}

严格按 JSON 返回：
{{
  "success_patterns": ["特征1","特征2"],
  "failure_patterns": ["特征1","特征2"],
  "new_rules": ["规则1","规则2","规则3"]
}}"""}
    ], temperature=0.7)

    if not result:
        return
    try:
        clean     = result.strip().replace("```json","").replace("```","").strip()
        analysis  = json.loads(clean)
        new_rules = analysis.get("new_rules", [])
        if new_rules:
            old_rules = profile["prompt_rules"]["rules"]
            merged    = list(dict.fromkeys(old_rules + new_rules))
            profile["prompt_rules"]["rules"]        = merged
            profile["prompt_rules"]["version"]     += 1
            profile["prompt_rules"]["last_updated"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            print(f"✅ 规则更新至 v{profile['prompt_rules']['version']}: {new_rules}")

        # 标记为已分析（用 recorded_at，不再写 analyzed 字段）
        for log in logs:
            _analyzed_ats.add(log["recorded_at"])

        # 从成功案例提取程序性 skill
        if good:
            _extract_learned_skill(profile, good)

        save_profile(profile)
    except Exception as e:
        print(f"案例分析解析失败: {e}")


def _extract_learned_skill(profile: dict, good_cases: list):
    """从成功案例中提取可复用的回复模式，写入 profile["learned_skills"]"""
    from memory.schema import default_learned_skill
    if len(good_cases) < 3:
        return
    result = call_deepseek([
        {"role": "system", "content": "从成功的问答案例里提取一个可复用的回复模式，严格按JSON返回，不要多余文字。"},
        {"role": "user", "content": f"""
案例：{json.dumps([{"q": r["question"], "a": r["reply"]} for r in good_cases[:5]], ensure_ascii=False)}

返回格式：
{{
  "skill_name": "这类问题的名称",
  "trigger": "触发关键词，逗号分隔",
  "pattern": "成功的回复策略，一句话"
}}"""}
    ], temperature=0.3)
    if not result:
        return
    try:
        skill = json.loads(result.strip().replace("```json","").replace("```",""))
        existing = next((s for s in profile["learned_skills"]
                        if s["skill_name"] == skill["skill_name"]), None)
        if existing:
            existing["validated_times"] += 1
            existing["last_success"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        else:
            profile["learned_skills"].append(
                default_learned_skill(skill["skill_name"], skill["trigger"], skill["pattern"])
            )
        print(f"✅ 程序性记忆更新: {skill['skill_name']}")
        save_profile(profile)   # ← 修复：必须传入 profile 才能真正写入磁盘
    except Exception as e:
        print(f"skill提取失败: {e}")
