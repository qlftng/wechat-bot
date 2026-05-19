"""早 08:00 触发 AI 早报"""
import time
import threading
from datetime import datetime, timedelta
from config import TAVILY_API_KEY
from pipeline.news import fetch_ai_news, generate_ai_morning_news


def send_morning_news(group: str, send_func):
    print(f"\n🌅 [{group}] 开始生成 AI 早报...")
    raw    = fetch_ai_news()
    if not raw:
        print("❌ 早报搜索无结果（可能未配置 Tavily API key）")
        return
    result = generate_ai_morning_news(raw)

    if not result:
        print("❌ 早报生成失败")
        return

    today     = datetime.now().strftime("%m月%d日")
    news_text = f"🌅 {today} AI 早报\n{'='*20}\n{result}\n{'='*20}\n💡 每日8点准时推送"
    send_func(news_text)
    print(f"✅ [{group}] AI 早报已发送")


def start_morning_news_scheduler(group: str, send_func_factory):
    """如果没有配置 Tavily API key，不启动早报调度器"""
    if not TAVILY_API_KEY or "你的" in TAVILY_API_KEY:
        print("⚠️ 未配置 Tavily API key，跳过 AI 早报调度器")
        return

    def _loop():
        while True:
            now    = datetime.now()
            # 先算今天08:00，已过则推到明天（用 <= 防边界相等）
            today_8am = now.replace(hour=8, minute=0, second=5, microsecond=0)
            if today_8am <= now:
                today_8am += timedelta(days=1)
            target = today_8am
            wait   = max((target - now).total_seconds(), 60)  # 最少等60秒，防异常立即触发
            print(f"⏰ 早报调度器：now={now.strftime('%H:%M:%S')} target={target.strftime('%Y-%m-%d %H:%M:%S')}（{int(wait)}秒后）")
            time.sleep(wait)
            try:
                send_morning_news(group, send_func_factory())
            except Exception as e:
                print(f"❌ 早报推送失败: {e}")

    threading.Thread(target=_loop, daemon=True).start()
    print("✅ AI 早报调度器已启动")
