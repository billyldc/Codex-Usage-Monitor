#!/usr/bin/env python3
"""Alfred Script Filter: Codex / ChatGPT plan usage.

Fetches `account/rateLimits/read` from the local `codex app-server` via JSON-RPC
over stdio. Requires the user to have already run `codex login` (ChatGPT auth);
no API key, cookie, or session token is needed.
"""
import json
import os
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone

CODEX_BIN = shutil.which("codex") or os.path.expanduser(
    "~/.nvm/versions/node/v22.15.0/bin/codex"
)
USAGE_PAGE = "https://chatgpt.com/#settings"
STATUS_URL = "https://status.openai.com/api/v2/summary.json"
STATUS_PAGE = "https://status.openai.com"

CACHE_DIR = os.environ.get(
    "alfred_workflow_cache",
    os.path.join(os.environ.get("TMPDIR", "/tmp"), "codex-usage-alfred"),
)
os.makedirs(CACHE_DIR, exist_ok=True)
USAGE_CACHE = os.path.join(CACHE_DIR, "usage.json")
STATUS_CACHE = os.path.join(CACHE_DIR, "status.json")
USAGE_TTL = 60        # codex app-server spawn is ~500ms; cache hot reads
STATUS_TTL = 120

LANG = os.environ.get("CODEX_USAGE_LANG", "zh").strip().lower()
if LANG not in ("zh", "en"):
    LANG = "zh"

S = {
    "5h":              {"zh": "5 小时用量",       "en": "5-Hour Usage"},
    "7d":              {"zh": "7 天用量",         "en": "7-Day Usage"},
    "plan":            {"zh": "套餐",            "en": "Plan"},
    "credits":         {"zh": "余额",            "en": "Credits"},
    "credits_unlim":   {"zh": "无限",            "en": "unlimited"},
    "credits_none":    {"zh": "无",              "en": "none"},
    "reset_in":        {"zh": "后重置",          "en": "until reset"},
    "reset_done":      {"zh": "已重置",          "en": "resets now"},
    "no_reset":        {"zh": "暂无重置时间",     "en": "no reset time"},
    "open_settings":   {"zh": "回车打开 ChatGPT 设置", "en": "Enter to open ChatGPT settings"},
    "fetch_fail":      {"zh": "获取用量失败",     "en": "Failed to fetch usage"},
    "no_login":        {"zh": "请先运行 codex login", "en": "Please run codex login first"},
    "rate_limited":    {"zh": "已被限流，使用缓存", "en": "Rate limited; serving cache"},
    "cached":          {"zh": "缓存",            "en": "cached"},
    "status_ok":       {"zh": "所有服务正常",     "en": "All Systems Operational"},
    "status_minor":    {"zh": "部分服务降级",     "en": "Partially Degraded"},
    "status_major":    {"zh": "主要服务中断",     "en": "Major Outage"},
    "status_critical": {"zh": "严重服务中断",     "en": "Critical Outage"},
    "status_unknown":  {"zh": "状态未知",         "en": "Status unknown"},
    "status_title":    {"zh": "OpenAI 服务状态",  "en": "OpenAI Status"},
    "status_open":     {"zh": "回车打开 status.openai.com", "en": "Enter to open status.openai.com"},
    "active_inc":      {"zh": "个活跃事件",       "en": "active incident(s)"},
    "rl_reached":      {"zh": "限额已达",         "en": "Limit reached"},
}


def t(k):
    return S.get(k, {}).get(LANG, k)


# ── Codex JSON-RPC ────────────────────────────────────────────────
def fetch_rate_limits(timeout=15):
    """Spawn `codex app-server` and call account/rateLimits/read."""
    if not CODEX_BIN or not os.path.exists(CODEX_BIN):
        raise RuntimeError("codex CLI not found")

    proc = subprocess.Popen(
        [CODEX_BIN, "app-server", "--listen", "stdio://"],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        bufsize=0,
    )

    def send(req):
        proc.stdin.write((json.dumps(req) + "\n").encode())
        proc.stdin.flush()

    def recv_id(want_id, deadline):
        while True:
            if time.time() > deadline:
                raise TimeoutError("codex app-server did not reply in time")
            line = proc.stdout.readline()
            if not line:
                raise RuntimeError("codex app-server closed stdout")
            try:
                msg = json.loads(line)
            except Exception:
                continue
            if msg.get("id") == want_id:
                return msg

    try:
        deadline = time.time() + timeout
        send({
            "jsonrpc": "2.0", "id": 1, "method": "initialize",
            "params": {
                "clientInfo": {"name": "codex-usage-alfred", "version": "1.0", "title": "alfred"},
                "capabilities": {},
                "protocolVersion": "0.1.0",
            }
        })
        recv_id(1, deadline)

        send({"jsonrpc": "2.0", "id": 2, "method": "account/rateLimits/read", "params": {}})
        msg = recv_id(2, deadline)

        if "error" in msg:
            err = msg["error"]
            raise RuntimeError(f"{err.get('code')}: {err.get('message')}")
        return msg["result"]
    finally:
        try:
            proc.stdin.close()
        except Exception:
            pass
        try:
            proc.terminate()
            proc.wait(timeout=2)
        except Exception:
            try:
                proc.kill()
            except Exception:
                pass


# ── Cache ─────────────────────────────────────────────────────────
def cache_read(path, ttl):
    try:
        st = os.stat(path)
        if time.time() - st.st_mtime > ttl:
            return None
        with open(path) as f:
            return json.load(f)
    except Exception:
        return None


def cache_write(path, obj):
    try:
        with open(path, "w") as f:
            json.dump(obj, f)
    except Exception:
        pass


def cache_age(path):
    try:
        return int(time.time() - os.stat(path).st_mtime)
    except Exception:
        return None


# ── Status (statuspage.io) ────────────────────────────────────────
def fetch_status():
    cached = cache_read(STATUS_CACHE, STATUS_TTL)
    if cached is not None:
        return cached, cache_age(STATUS_CACHE)
    try:
        req = urllib.request.Request(STATUS_URL, headers={"User-Agent": "codex-usage-alfred/1.0"})
        with urllib.request.urlopen(req, timeout=4) as r:
            data = json.loads(r.read().decode())
        cache_write(STATUS_CACHE, data)
        return data, 0
    except Exception:
        stale = cache_read(STATUS_CACHE, 10**9)
        return stale, cache_age(STATUS_CACHE) if stale else None


# ── Formatting ────────────────────────────────────────────────────
def usage_bar(pct, width=20):
    filled = max(0, min(width, int(round(pct / 100 * width))))
    return "█" * filled + "░" * (width - filled)


def usage_icon(pct):
    if pct >= 90:
        return "🔴"
    if pct >= 70:
        return "🟡"
    if pct >= 40:
        return "🟠"
    return "🟢"


def fmt_reset(resets_at):
    if not resets_at:
        return t("no_reset")
    delta = int(resets_at) - int(time.time())
    if delta <= 0:
        return t("reset_done")
    d, rem = divmod(delta, 86400)
    h, rem = divmod(rem, 3600)
    m, _ = divmod(rem, 60)
    parts = []
    if d:
        parts.append(f"{d}d")
    if h:
        parts.append(f"{h}h")
    parts.append(f"{m}m")
    return " ".join(parts) + " " + t("reset_in")


def status_label(indicator):
    return {
        "none":     t("status_ok"),
        "minor":    t("status_minor"),
        "major":    t("status_major"),
        "critical": t("status_critical"),
    }.get(indicator, t("status_unknown"))


def status_icon(indicator):
    return {"none": "🟢", "minor": "🟡", "major": "🟠", "critical": "🔴"}.get(indicator, "⚪")


# ── Items ─────────────────────────────────────────────────────────
def window_item(snap, key, title_key):
    """snap is a RateLimitWindow dict."""
    if not snap:
        return None
    pct = float(snap.get("usedPercent", 0))
    resets_at = snap.get("resetsAt")
    return {
        "uid": f"codex-{key}",
        "title": f"{usage_icon(pct)}  {t(title_key)}: {pct:.1f}%   {usage_bar(pct)}",
        "subtitle": f"{fmt_reset(resets_at)} · {t('open_settings')}",
        "arg": USAGE_PAGE,
        "valid": True,
        "icon": {"path": "icon.png"},
    }


def plan_item(snap, age_sec):
    plan = (snap.get("planType") or "?").replace("_", " ")
    credits = snap.get("credits") or {}
    if credits.get("unlimited"):
        cred_str = t("credits_unlim")
    elif credits.get("hasCredits"):
        bal = credits.get("balance")
        cred_str = f"${bal}" if bal else t("credits_unlim")
    else:
        cred_str = t("credits_none")
    cache_note = f" · {t('cached')} {age_sec}s" if age_sec else ""
    rl_reached = snap.get("rateLimitReachedType")
    suffix = f" · ⚠️ {t('rl_reached')}" if rl_reached else ""
    return {
        "uid": "codex-plan",
        "title": f"📦 {t('plan')}: {plan.upper()} · {t('credits')}: {cred_str}{suffix}",
        "subtitle": f"limitId={snap.get('limitId') or '-'}{cache_note}",
        "arg": USAGE_PAGE,
        "valid": True,
        "icon": {"path": "icon.png"},
    }


def status_item():
    data, age = fetch_status()
    if not data:
        return {
            "uid": "openai-status",
            "title": f"⚪ {t('status_unknown')}",
            "subtitle": t("status_open"),
            "arg": STATUS_PAGE,
            "valid": True,
            "icon": {"path": "icon.png"},
        }
    indicator = (data.get("status") or {}).get("indicator", "none")
    incidents = data.get("incidents") or []
    title = f"{status_icon(indicator)} {t('status_title')}: {status_label(indicator)}"
    if incidents:
        title += f" · {len(incidents)} {t('active_inc')}"
    subtitle = t("status_open")
    if age is not None:
        subtitle += f" · {t('cached')} {age}s"
    inc_summary = "; ".join(i.get("name", "") for i in incidents[:3])
    if inc_summary:
        subtitle = inc_summary + " · " + subtitle
    return {
        "uid": "openai-status",
        "title": title,
        "subtitle": subtitle,
        "arg": STATUS_PAGE,
        "valid": True,
        "icon": {"path": "icon.png"},
    }


def error_item(msg, sub=""):
    return {
        "uid": "codex-err",
        "title": msg,
        "subtitle": sub,
        "arg": USAGE_PAGE,
        "valid": True,
        "icon": {"path": "icon.png"},
    }


# ── Main ──────────────────────────────────────────────────────────
def main():
    items = []

    cached = cache_read(USAGE_CACHE, USAGE_TTL)
    if cached is not None:
        result = cached
        age = cache_age(USAGE_CACHE)
    else:
        try:
            result = fetch_rate_limits()
            cache_write(USAGE_CACHE, result)
            age = 0
        except Exception as e:
            stale = cache_read(USAGE_CACHE, 10**9)
            if stale:
                result = stale
                age = cache_age(USAGE_CACHE)
                items.append(error_item(t("rate_limited"), str(e)[:120]))
            else:
                msg = str(e)
                if "not found" in msg or "No such file" in msg:
                    items.append(error_item(t("no_login"), msg[:160]))
                else:
                    items.append(error_item(t("fetch_fail"), msg[:160]))
                print(json.dumps({"items": items}, ensure_ascii=False))
                return

    snap = result.get("rateLimits") or {}
    primary = window_item(snap.get("primary"), "primary", "5h")
    secondary = window_item(snap.get("secondary"), "secondary", "7d")
    if primary:
        items.append(primary)
    if secondary:
        items.append(secondary)
    items.append(plan_item(snap, age))
    items.append(status_item())

    print(json.dumps({"items": items}, ensure_ascii=False))


if __name__ == "__main__":
    main()
