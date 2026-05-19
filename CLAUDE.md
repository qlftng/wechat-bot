# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## 规则

- 每次回复用户时必须使用中文。

## Overview

WeChat group chat bot that controls the WeChat Windows desktop client via UI automation (`wx4py` + `pywinauto`). Listens to group messages, replies via DeepSeek API, summarizes discussions, and generates daily digests and AI morning news. **Windows-only.**

Start: `py -3 main.py` (WeChat must be logged in and visible).

There is no `requirements.txt` (deleted). Key dependencies: `wx4py`, `pywinauto`, `tavily`, `requests`.

## Module map

```
main.py                          # Entry point — wires everything together, starts scheduler threads, blocks on process_groups()
                                 #   Also contains _patch_listener_creation() monkey-patch: fixes ListControl reuse by
                                 #   re-locating msg_list on every _poll_session call, distinguishes group/private via AutomationId
config.py                        # All configuration: API keys, file paths, time windows, thresholds

wechat/
  client.py                      # WeChatClient factory + send helper
  patches.py                     # Monkey-patches wx4py internals (_ensure_subwindow, _open_chat_once)
  guardian.py                    # Background daemon: uiautomation finds main window via GetRootControl(),
                                 #   L._find_message_list() checks private_message_list vs chat_message_list,
                                 #   calls open_chat to switch back when in private chat

bot/
  dispatch.py                    # handle_message() callback — dedup, collect non-@ msgs, rate-limit, route @-mentions
  intent.py                      # route_intent() → 总结/精华/早报/对话 ; needs_search() → yes/no
  brain.py                       # brain_reply() dispatches intent → do_summary/do_digest/do_chat_with_search
  llm.py                         # call_deepseek() — raw HTTP POST to DeepSeek API (no SDK)
  context.py                     # Per-sender conversation memory (in-memory dict, max 8 turns, lost on restart)
  persona.py                     # System prompt builder, group style learning, reply logging, rule self-evolution
  skills/
    search.py                    # multi_search() — Tavily + Serper in parallel threads, LLM-generated English query

pipeline/
  filter.py                      # Three-layer message gate: source verification (UIA title), geometry (1–500 chars), blacklist regex
  summary.py                     # do_summary() — LLM identifies topic boundaries, writes chunks+summaries to SQLite
  digest.py                      # Four-layer daily digest pipeline + do_digest() query interface
  news.py                        # fetch_ai_news() + generate_ai_morning_news() — Tavily search + LLM formatting

schedule/
  digest.py                      # Runs daily at 00:00 — triggers run_daily_digest()
  news.py                        # Runs daily at 08:00 — triggers AI morning news generation + send
  report.py                      # Monday weekly report check + hourly poll loop

risk/
  control.py                     # Sliding-window rate limiter (max 6 replies/min)

memory/
  schema.py                      # Default data structures (chat_data, profile, digest)
  store.py                       # SQLite data layer (append_message, upsert_chunk, etc.) + JSON for profile/digests

growth/
  __init__.py                    # Placeholder — "活跃气氛" third feature line, not yet implemented
```

## Data files

| File | Schema | Purpose |
|------|--------|---------|
| `wechat_data.db` | SQLite: messages/chunks/summaries tables | Primary data store — all group messages, topic chunks, and summaries |
| `profile.json` | `{group_style, reply_logs[], prompt_rules, weekly_report}` | Group style profile, reply history, self-evolved prompt rules |
| `seen_msgs.json` | `[md5, ...]` (last 1000) | Dedup hashes of processed messages |
| `digests/YYYY-MM-DD.json` | `{date, items[{topic, key_point, who_raised, resources, value_score}]}` | Daily digests (value_score ≥3 only) |

Messages, chunks, and summaries use SQLite with WAL mode. Profile, seen, and digests remain as JSON. Retention policy auto-deletes messages older than 90 days that have been archived (chunk_id IS NOT NULL).

## Message flow

1. `main.py` calls `wx.process_groups()` with `handle_message` as callback
2. **Non-@ messages** → MD5 dedup check → `three_layer_filter()` → `append_message()` to SQLite
3. **@-mentions** → mark followup signal → `RiskControl.can_reply()` gate → `route_intent()` → `brain_reply()` → reply returned to wx4py for auto-send
4. Bot's own replies are excluded from collection via prefix matching in `_BOT_REPLY_PREFIXES` (`pipeline/filter.py:22`)

## Key constraints

- WeChat desktop must be logged in and visible (not minimized — but filter treats minimized as "pass" to avoid false blocks).
- Python 3.10+ (`py -3` launcher — no version-specific syntax/deps).
- Conversation context is in-memory (`bot/context.py`), lost on restart.
- New reply formats must be added to `_BOT_REPLY_PREFIXES` in `pipeline/filter.py` or the bot will collect its own messages.
- Rate limit: 6 replies/min sliding window (`risk/control.py`).
- `config.py` contains plaintext API keys — never commit to a public repo.

## Storage details

`memory/store.py` uses a **dual backend**: SQLite (`wechat_data.db`, via `_db_path`) for `messages`/`chunks`/`summaries` tables, and JSON (`chat_data.json`) for backward-compatible `load_data()`. The `append_message()` writes to SQLite only; `load_data()` reads from JSON as a fallback.
