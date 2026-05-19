# ========== API Keys ==========
# 复制此文件为 config.py 并填入你的密钥
DEEPSEEK_API_KEY = "sk-你的DeepSeek密钥"
TAVILY_API_KEY   = "tvly-你的Tavily密钥"
SERPER_API_KEY   = "你的Serper密钥"

# ========== WeChat ==========
LISTEN_GROUPS    = ["你要监听的群名"]
BOT_NAME         = "机器人昵称"

# ========== 文件路径 ==========
DATA_FILE        = "chat_data.json"
PROFILE_FILE     = "profile.json"
SEEN_FILE        = "seen_msgs.json"
DIGEST_DIR       = "digests"

# ========== 风控 ==========
MAX_REPLIES_PER_MIN = 6

# ========== 时间窗口 ==========
FOLLOWUP_WINDOW  = 300    # 5分钟追问窗口
ANALYZE_EVERY    = 20     # 每20条回复触发分析

# ========== 对话上下文 ==========
CONTEXT_MAX_TURNS   = 8

# ========== 守护线程 ==========
GUARDIAN_INTERVAL   = 15   # 秒
