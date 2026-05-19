# WeChat Bot — 微信群聊 AI 机器人

基于微信 Windows 桌面客户端 UI 自动化的群聊机器人，支持 @ 触发 AI 对话、话题总结、每日精华沉淀、AI 早报推送。

**Windows 专用**（依赖 UI 自动化，需微信客户端登录并保持可见）。

## 环境要求

- **Python 3.10+**（推荐 3.12，`py -3` 启动器）
- **微信 Windows 桌面客户端**（需登录且窗口可见）
- **Tesseract OCR**（可选，姓名识别功能需要）

## 安装

```bash
# 安装依赖
py -3 -m pip install wx4py pywinauto pythoncom pillow requests

# 搜索功能额外依赖
py -3 -m pip install tavily

# 验证安装
py -3 -c "import wx4py; import pywinauto; print('OK')"
```

## 配置

编辑 `config.py`，填入你的 API 密钥：

```python
DEEPSEEK_API_KEY = "sk-你的DeepSeek密钥"
TAVILY_API_KEY   = "tvly-你的Tavily密钥"    # 联网搜索+早报
SERPER_API_KEY   = "你的Serper密钥"         # 联网搜索备用
LISTEN_GROUPS    = ["你要监听的群名"]        # 必须在微信中已置顶
BOT_NAME         = "机器人群昵称"            # @ 触发的名字
```

## 启动

```bash
py -3 main.py
```

确保 WeChat 已登录、目标群聊窗口已打开。按 `Ctrl+C` 退出。

## 触发方式

在群里发送以下指令：

| 指令 | 功能 |
|------|------|
| `@机器人 总结一下` | 实时话题总结 |
| `@机器人 昨日精华` | 查询昨日精华沉淀 |
| `@机器人 任何问题` | AI 对话（联网搜索自动判断） |

定时任务（无需手动触发）：
- **每日 00:00** — 自动执行日精华沉淀
- **每日 08:00** — 自动推送 AI 早报

## 项目结构

```
main.py              启动入口，串起所有模块
config.py            配置（API密钥、群名、路径、阈值）
wechat/              ─── 微信客户端交互层 ───
  client.py            WeChatClient 工厂 + 发送封装
  patches.py           wx4py 内部方法 monkey-patch
  guardian.py          后台守护：检测私聊/群聊，自动切回群聊
bot/                 ─── 消息处理 + AI 核心 ───
  dispatch.py          handle_message 回调：去重、过滤、路由
  intent.py            意图识别：总结/精华/早报/对话/联网
  brain.py             按意图分发到具体处理函数
  llm.py               调 DeepSeek API（原始 HTTP）
  context.py           每用户对话记忆（内存，重启丢失）
  persona.py           系统提示词 + 群风格学习 + 规则进化
  skills/search.py     多引擎联网搜索（Tavily + Serper 并行）
pipeline/            ─── 消息流水线 ───
  filter.py            三层门禁：来源校验 + 几何校验 + 黑名单
  summary.py           实时话题总结（识别边界、归档）
  digest.py            四层日精华沉淀流水线
  news.py              AI 早报抓取 + 排版
schedule/            ─── 定时任务 ───
  digest.py            每日 00:00 触发精华沉淀
  news.py              每日 08:00 触发早报生成
  report.py            周报检查 + 每小时轮询
risk/                ─── 风控 ───
  control.py           滑动窗口速率限制（6条/分钟）
memory/              ─── 数据层 ───
  schema.py            默认数据结构
  store.py             SQLite 读写 + JSON 兼容层
growth/              ─── 活跃气氛（待实现）───
```

## 消息处理流程

```
微信消息 → handle_message()
  ├── 非@消息 → MD5去重 → 三层过滤 → 写入 SQLite
  └── @消息   → 风控检查 → 意图识别 → AI 回复 → 自动发送
                                        └── 记录日志
```

## 数据存储

| 文件 | 格式 | 用途 |
|------|------|------|
| `wechat_data.db` | SQLite (WAL) | 消息、话题块、总结 |
| `profile.json` | JSON | 群画像、回复日志、规则 |
| `seen_msgs.json` | JSON | 去重哈希（最近1000条） |
| `digests/YYYY-MM-DD.json` | JSON | 每日精华（评分≥3） |

## 注意事项

- 微信窗口不能最小化（但 filter 会把最小化当"放行"以避免误拦）
- 对话记忆存在内存里，重启丢失
- 机器人回复格式变更需同步更新 `pipeline/filter.py` 的 `_BOT_REPLY_PREFIXES`
- `config.py` 含明文密钥，**切勿提交公开仓库**
