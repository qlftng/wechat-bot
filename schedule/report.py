"""周一触发周报"""
import time
import threading
from datetime import datetime, timedelta
from bot.llm import call_deepseek
from memory.store import load_profile, save_profile


def check_weekly_report(send_func):
    profile = load_profile()
    last    = profile["weekly_report"]["last_report_at"]
    if last:
        last_dt = datetime.strptime(last, "%Y-%m-%d %H:%M:%S")
        if datetime.now() - last_dt < timedelta(days=7):
            return
    if datetime.now().weekday() != 0:
        return

    print("📊 生成周报...")
    logs = profile["reply_logs"]
    if len(logs) < 5:
        return

    total      = len(logs)
    good_count = sum(1 for r in logs if r.get("followed_up"))
    bad_count  = sum(1 for r in logs if r.get("silence_after"))
    good_rate  = round(good_count / total * 100) if total else 0
    best       = next((r for r in logs if r.get("followed_up")),   None)
    worst      = next((r for r in logs if r.get("silence_after")), None)

    result = call_deepseek([
        {"role": "system", "content": "你是AI助手运营分析师，擅长撰写简洁有洞察力的周报。"},
        {"role": "user",   "content": f"""根据数据生成本周机器人复盘报告：

总回复：{total} 条
有效回复：{good_count} 条（{good_rate}%）
无效回复：{bad_count} 条
规则版本：v{profile['prompt_rules']['version']}
最佳案例：{best['question'] if best else '无'} → {best['reply'][:50] if best else '无'}
最差案例：{worst['question'] if worst else '无'} → {worst['reply'][:50] if worst else '无'}

生成简洁周报，包含：本周表现、主要问题、下周改进方向，200字以内。"""}
    ], temperature=0.7)

    if not result:
        return

    report_text = (
        f"📊 机器人本周复盘报告\n"
        f"{'='*20}\n"
        f"{result}\n"
        f"{'='*20}\n"
        f"📈 有效回复率：{good_rate}%（{good_count}/{total}）\n"
        f"🔧 当前规则版本：v{profile['prompt_rules']['version']}"
    )
    send_func(report_text)

    profile["weekly_report"]["last_report_at"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    profile["weekly_report"]["reports"].append({
        "time":    datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "content": report_text
    })
    save_profile(profile)
    print("✅ 周报已发送")


def start_weekly_report_scheduler(send_func_factory):
    def _loop():
        while True:
            time.sleep(3600)
            try:
                check_weekly_report(send_func_factory())
            except Exception as e:
                print(f"周报检查失败: {e}")

    threading.Thread(target=_loop, daemon=True).start()
    print("✅ 周报调度器已启动")
