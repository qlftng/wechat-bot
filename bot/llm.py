"""LLM API 调用 —— 所有模块的底层依赖"""
import requests
from config import DEEPSEEK_API_KEY


def call_deepseek(messages: list, temperature: float = 0.9) -> str:
    import time
    url     = "https://api.deepseek.com/v1/chat/completions"
    headers = {
        "Authorization": f"Bearer {DEEPSEEK_API_KEY}",
        "Content-Type":  "application/json"
    }
    payload = {
        "model":       "deepseek-chat",
        "messages":    messages,
        "temperature": temperature
    }
    try:
        print(f"[LLM] 开始请求 DeepSeek API，消息数={len(messages)}，timeout=30s")
        t0 = time.time()
        r = requests.post(url, headers=headers, json=payload, timeout=30)
        elapsed = time.time() - t0
        print(f"[LLM] 收到响应，状态码={r.status_code}，耗时={elapsed:.1f}s")
        data = r.json()
        if isinstance(data, dict) and "choices" in data and data["choices"]:
            content = data["choices"][0]["message"]["content"]
            print(f"[LLM] 解析成功，内容长度={len(content)}")
            return content
        print(f"[LLM] 响应结构异常: {data}")
    except requests.exceptions.Timeout:
        print(f"[LLM] 请求超时（30s）")
    except requests.exceptions.ConnectionError as e:
        print(f"[LLM] 连接失败: {e}")
    except requests.exceptions.RequestException as e:
        print(f"[LLM] 网络异常: {e}")
    except (KeyError, IndexError, ValueError) as e:
        print(f"[LLM] 响应解析失败: {e}")
    except Exception as e:
        print(f"[LLM] 未知错误: {e}")
    return None
