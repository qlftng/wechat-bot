"""凌晨 00:00 触发每日精华沉淀"""
import time
import threading
from datetime import datetime, timedelta
from pipeline.digest import run_daily_digest


def start_digest_scheduler(group: str):
    def _loop():
        while True:
            now           = datetime.now()
            next_midnight = (now + timedelta(days=1)).replace(
                hour=0, minute=0, second=5, microsecond=0
            )
            wait = max((next_midnight - now).total_seconds(), 60)  # 最少等60秒
            print(f"⏰ 精华调度器：now={now.strftime('%H:%M:%S')} next={next_midnight.strftime('%Y-%m-%d %H:%M:%S')}（{int(wait)}秒后）")
            time.sleep(wait)
            try:
                run_daily_digest(group)
            except Exception as e:
                print(f"❌ 精华沉淀失败: {e}")

    threading.Thread(target=_loop, daemon=True).start()
    print("✅ 精华沉淀调度器已启动")
