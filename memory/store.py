"""数据持久化层 —— SQLite + JSON 双轨存储

设计原则：
  - 对外 API 与 JSON 时代完全兼容（load_data() / save_data() 等）
  - 内部以 SQLite 为唯一真实数据源
  - JSON 保留为迁移期间的临时兼容层，新数据只写 SQLite
  - retention 策略在 load_data() 时自动执行，不污染业务逻辑

数据库文件：wechat_data.db（与 chat_data.json 并存，迁移完成后可删除 json）
"""
import sqlite3
import json
import os
import threading
import time
from datetime import datetime
from contextlib import contextmanager

from config import DATA_FILE, PROFILE_FILE, SEEN_FILE, DIGEST_DIR

# ==================== 全局配置 ====================

DB_FILE = "wechat_data.db"
_MESSAGES_RETENTION_DAYS = 90   # 消息超过 N 天自动删除
_RETENTION_CHECK_INTERVAL = 3600  # 距上次清理 N 秒才再次清理（避免每次 load 都触发）

_last_retention_at: float = 0.0  # 上次执行 retention 的时间戳

# ==================== 连接池 ====================

_db_path = os.path.join(os.path.dirname(DB_FILE) or ".", DB_FILE)
_conn = sqlite3.connect(_db_path, check_same_thread=False)
_conn.row_factory = sqlite3.Row
with _conn:
    _conn.execute("PRAGMA journal_mode=WAL")        # 写优化：WAL 模式
    _conn.execute("PRAGMA synchronous=NORMAL")      # 平衡安全与性能
    _conn.execute("PRAGMA cache_size=-64000")       # 64MB 缓存
    _conn.execute("PRAGMA foreign_keys=ON")          # 开启外键约束

_lock = threading.Lock()  # 替代原来的 _data_lock，所有写操作走同一把锁


class _CursorCtx:
    """线程安全的游标包装：对外表现为游标（cur.execute/fetchone/lastrowid），
    内部每次 __enter__ 从 _conn 取新游标（保证 SQLite 隔离）。
    """
    def __enter__(self):
        self._cur = _conn.cursor()
        return self
    def __exit__(self, *args):
        try:
            _conn.commit()
        except sqlite3.OperationalError:
            _conn.execute("ROLLBACK")

    def execute(self, sql, *a, **kw):
        return self._cur.execute(sql, *a, **kw)
    def executemany(self, sql, seq):
        return self._cur.executemany(sql, seq)
    def fetchone(self):
        return self._cur.fetchone()
    def fetchall(self):
        return self._cur.fetchall()
    @property
    def lastrowid(self):
        return self._cur.lastrowid


_conn_ctx = _CursorCtx


# ==================== Schema 初始化 ====================

def _init_db():
    """建表 + 建索引，只在文件不存在时执行"""
    with _conn_ctx() as cur:
        cur.execute("""
            CREATE TABLE IF NOT EXISTS messages (
                id         INTEGER PRIMARY KEY AUTOINCREMENT,
                msg_id     INTEGER UNIQUE NOT NULL,
                time       TEXT    NOT NULL,
                group_name TEXT    NOT NULL,
                sender     TEXT    NOT NULL,
                content    TEXT    NOT NULL,
                chunk_id   INTEGER DEFAULT NULL
            )
        """)
        cur.execute("CREATE INDEX IF NOT EXISTS idx_messages_group ON messages(group_name)")
        cur.execute("CREATE INDEX IF NOT EXISTS idx_messages_chunk  ON messages(chunk_id)")
        cur.execute("CREATE INDEX IF NOT EXISTS idx_messages_time   ON messages(time)")

        cur.execute("""
            CREATE TABLE IF NOT EXISTS chunks (
                id          INTEGER PRIMARY KEY AUTOINCREMENT,
                group_name  TEXT    NOT NULL,
                topic       TEXT    NOT NULL,
                time_start  TEXT,
                time_end    TEXT,
                message_ids TEXT    NOT NULL,
                keywords    TEXT    NOT NULL
            )
        """)
        cur.execute("CREATE INDEX IF NOT EXISTS idx_chunks_group ON chunks(group_name)")

        cur.execute("""
            CREATE TABLE IF NOT EXISTS summaries (
                id         INTEGER PRIMARY KEY AUTOINCREMENT,
                chunk_id   INTEGER NOT NULL,
                group_name TEXT    NOT NULL,
                time       TEXT    NOT NULL,
                content    TEXT    NOT NULL,
                FOREIGN KEY (chunk_id) REFERENCES chunks(id) ON DELETE CASCADE
            )
        """)
        cur.execute("CREATE INDEX IF NOT EXISTS idx_summaries_chunk ON summaries(chunk_id)")


_init_db()


# ==================== 迁移层（JSON → SQLite，一次性） ====================

def _migrate_json_to_sqlite():
    """检测旧版 chat_data.json，如有数据则一次性迁移到 SQLite，然后重命名备份"""
    if not os.path.exists(DATA_FILE):
        return
    try:
        with open(DATA_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
    except (json.JSONDecodeError, OSError):
        os.rename(DATA_FILE, DATA_FILE + ".broken")
        return

    if not data.get("messages") and not data.get("chunks") and not data.get("summaries"):
        return

    print(f"📦 检测到旧数据 chat_data.json，开始一次性迁移...")
    with _conn_ctx() as cur:
        for m in data.get("messages", []):
            cur.execute(
                "INSERT OR IGNORE INTO messages(msg_id,time,group_name,sender,content,chunk_id) VALUES(?,?,?,?,?,?)",
                (m.get("id", 0), m.get("time",""), m.get("group",""), m.get("sender",""),
                 m.get("content",""), m.get("chunk_id"))
            )
        for c in data.get("chunks", []):
            cur.execute(
                "INSERT OR IGNORE INTO chunks(group_name,topic,time_start,time_end,message_ids,keywords) VALUES(?,?,?,?,?,?)",
                (c.get("group",""), c.get("topic",""), c.get("time_start",""), c.get("time_end",""),
                 json.dumps(c.get("message_ids",[])), json.dumps(c.get("keywords",[])))
            )
        for s in data.get("summaries", []):
            cur.execute(
                "INSERT OR IGNORE INTO summaries(chunk_id,group_name,time,content) VALUES(?,?,?,?)",
                (s.get("chunk_id",0), s.get("group",""), s.get("time",""), s.get("content",""))
            )

    bak_path = DATA_FILE + f".bak.{int(time.time())}"
    os.rename(DATA_FILE, bak_path)
    print(f"✅ 迁移完成，备份为 {bak_path}，新数据将写入 SQLite")


# 启动时尝试迁移（幂等：若无 JSON 文件则直接跳过）
_migrate_json_to_sqlite()


# ==================== Retention 策略 ====================

def _run_retention():
    """删除 N 天前的消息，保持数据库体积可控"""
    global _last_retention_at
    if time.time() - _last_retention_at < _RETENTION_CHECK_INTERVAL:
        return
    _last_retention_at = time.time()
    cutoff = (
        datetime.now() - __import__("datetime").timedelta(days=_MESSAGES_RETENTION_DAYS)
    ).strftime("%Y-%m-%d %H:%M:%S")
    try:
        with _conn_ctx() as cur:
            cur.execute("SELECT COUNT(*) FROM messages WHERE time < ? AND chunk_id IS NOT NULL", (cutoff,))
            deleted = cur.fetchone()[0]
            if deleted:
                cur.execute("DELETE FROM messages WHERE time < ? AND chunk_id IS NOT NULL", (cutoff,))
                cur.execute("VACUUM")
                print(f"[Retention] cleaned {deleted} msgs older than {cutoff}")
    except Exception as e:
        print(f"[Retention] failed: {e}")


# ==================== Chat Data API（兼容旧接口） ====================

def load_data() -> dict:
    """从 SQLite 读取全部数据，格式与旧 JSON 接口完全一致"""
    _run_retention()
    with _conn_ctx() as cur:
        msgs = [
            {
                "id":       r["msg_id"],
                "time":     r["time"],
                "group":    r["group_name"],
                "sender":   r["sender"],
                "content":  r["content"],
                "chunk_id": r["chunk_id"],
            }
            for r in cur.execute("SELECT * FROM messages ORDER BY id")
        ]
        chunks = [
            {
                "id":          r["id"],
                "group":       r["group_name"],
                "topic":       r["topic"],
                "time_start":  r["time_start"],
                "time_end":    r["time_end"],
                "message_ids": json.loads(r["message_ids"]),
                "keywords":    json.loads(r["keywords"]),
            }
            for r in cur.execute("SELECT * FROM chunks ORDER BY id")
        ]
        summaries = [
            {
                "id":       r["id"],
                "chunk_id": r["chunk_id"],
                "group":    r["group_name"],
                "time":     r["time"],
                "content":  r["content"],
            }
            for r in cur.execute("SELECT * FROM summaries ORDER BY id")
        ]
    return {"messages": msgs, "chunks": chunks, "summaries": summaries}


def save_data(data: dict):
    """全量写入（替换）：messages 全量 DELETE+INSERT；chunks/summaries 增量 upsert"""
    with _lock:
        with _conn_ctx() as cur:
            # Messages：全量替换（因为 chunk_id 会被频繁更新）
            cur.execute("DELETE FROM messages")
            for m in data.get("messages", []):
                cur.execute(
                    "INSERT INTO messages(msg_id,time,group_name,sender,content,chunk_id) VALUES(?,?,?,?,?,?)",
                    (m.get("id",0), m.get("time",""), m.get("group",""), m.get("sender",""),
                     m.get("content",""), m.get("chunk_id"))
                )

            # Chunks：按 ID upsert（新增或更新）
            for c in data.get("chunks", []):
                cur.execute(
                    "INSERT OR REPLACE INTO chunks(id,group_name,topic,time_start,time_end,message_ids,keywords) "
                    "VALUES(?,?,?,?,?,?,?)",
                    (c.get("id",0), c.get("group",""), c.get("topic",""), c.get("time_start",""),
                     c.get("time_end",""), json.dumps(c.get("message_ids",[])), json.dumps(c.get("keywords",[])))
                )

            # Summaries：按 ID upsert
            for s in data.get("summaries", []):
                cur.execute(
                    "INSERT OR REPLACE INTO summaries(id,chunk_id,group_name,time,content) VALUES(?,?,?,?,?)",
                    (s.get("id",0), s.get("chunk_id",0), s.get("group",""), s.get("time",""), s.get("content",""))
                )


# ==================== 增量写入 API（供 dispatch.py 追加单条消息用）====================

def append_message(time: str, group: str, sender: str, content: str) -> int:
    """追加一条消息到数据库，返回其 msg_id"""
    with _lock:
        with _conn_ctx() as cur:
            row = cur.execute(
                "SELECT MAX(msg_id) FROM messages WHERE group_name = ?", (group,)
            ).fetchone()
            max_id = row[0] or 0 if row else 0
            new_id = max_id + 1
            try:
                cur.execute(
                    "INSERT OR IGNORE INTO messages(msg_id,time,group_name,sender,content) VALUES(?,?,?,?,?)",
                    (new_id, time, group, sender, content)
                )
            except sqlite3.IntegrityError:
                # 冲突 → 暴力重查全局 max，跳过这个 group
                row2 = cur.execute("SELECT MAX(msg_id) FROM messages").fetchone()
                new_id = (row2[0] or 0) + 1
                cur.execute(
                    "INSERT INTO messages(msg_id,time,group_name,sender,content) VALUES(?,?,?,?,?)",
                    (new_id, time, group, sender, content)
                )
            return new_id


def update_message_chunk_id(msg_id: int, chunk_id: int):
    """将消息标记为已归类（多次总结时增量更新）"""
    with _lock:
        with _conn_ctx() as cur:
            cur.execute(
                "UPDATE messages SET chunk_id = ? WHERE msg_id = ?", (chunk_id, msg_id)
            )


def upsert_chunk(group: str, topic: str, time_start: str, time_end: str,
                 message_ids: list, keywords: list) -> int:
    """Upsert 一个 chunk，返回 chunk id（新增时返回新建的 id，更新时返回已有 id）"""
    with _lock:
        with _conn_ctx() as cur:
            # 检查是否存在相同话题（同一 group + 相近 time）
            row = cur.execute(
                "SELECT id FROM chunks WHERE group_name=? AND topic=? LIMIT 1",
                (group, topic)
            ).fetchone()
            if row:
                chunk_id = row["id"]
                cur.execute(
                    "UPDATE chunks SET time_end=?,message_ids=?,keywords=? WHERE id=?",
                    (time_end, json.dumps(message_ids), json.dumps(keywords), chunk_id)
                )
            else:
                cur.execute(
                    "INSERT INTO chunks(group_name,topic,time_start,time_end,message_ids,keywords) "
                    "VALUES(?,?,?,?,?,?)",
                    (group, topic, time_start, time_end,
                     json.dumps(message_ids), json.dumps(keywords))
                )
                chunk_id = cur.lastrowid
            return chunk_id


def upsert_summary(chunk_id: int, group: str, time: str, content: str) -> int:
    """Upsert 一个 summary，返回 summary id"""
    with _lock:
        with _conn_ctx() as cur:
            cur.execute(
                "INSERT OR REPLACE INTO summaries(id,chunk_id,group_name,time,content) "
                "VALUES((SELECT id FROM summaries WHERE chunk_id=?),?,?,?,?)",
                (chunk_id, chunk_id, group, time, content)
            )
            return cur.lastrowid


# ==================== Profile（保持 JSON，不变） ====================

def load_profile() -> dict:
    from memory.schema import default_profile
    base = default_profile()
    if os.path.exists(PROFILE_FILE):
        try:
            with open(PROFILE_FILE, "r", encoding="utf-8") as f:
                loaded = json.load(f)
            base.update(loaded)          # 补全缺失的顶层键
            return base
        except (json.JSONDecodeError, OSError):
            pass
    return base


def save_profile(profile: dict):
    with _lock:
        with open(PROFILE_FILE, "w", encoding="utf-8") as f:
            json.dump(profile, f, ensure_ascii=False, indent=2)


# ==================== Seen（保持 JSON，不变） ====================

_profile_seen_lock = threading.Lock()

def load_seen() -> set:
    if os.path.exists(SEEN_FILE):
        with open(SEEN_FILE, "r", encoding="utf-8") as f:
            return set(json.load(f))
    return set()


def save_seen(seen: set):
    data = list(seen)[-1000:]
    with _profile_seen_lock:
        with open(SEEN_FILE, "w", encoding="utf-8") as f:
            json.dump(data, f)


# ==================== Digest（保持 JSON，不变） ====================

_digest_lock = threading.Lock()

def _digest_path(date_str: str) -> str:
    os.makedirs(DIGEST_DIR, exist_ok=True)
    return os.path.join(DIGEST_DIR, f"{date_str}.json")


def load_digest(date_str: str = None) -> dict:
    from datetime import datetime as dt
    path = _digest_path(date_str or dt.now().strftime("%Y-%m-%d"))
    if os.path.exists(path):
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    from memory.schema import default_digest
    return default_digest(date_str)


def save_digest(data: dict, date_str: str):
    path = _digest_path(date_str)
    with _digest_lock:
        with open(path, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
