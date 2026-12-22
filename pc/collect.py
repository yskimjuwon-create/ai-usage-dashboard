"""이 컴퓨터의 AI 서비스 사용량을 모아 usage.json을 만들고 USB로 연결된 폰에 보낸다.

데이터 출처 (모두 이 컴퓨터 안. 인증 파일·토큰은 열지 않는다)
- Claude : ~/.claude/projects 의 사용 기록 + `claude -p /usage` 의 한도 (모델 호출 없음)
- GPT    : ~/.codex 의 사용 기록 (토큰, 한도)
- Grok   : ~/.grok 의 사용 기록 (토큰, 주간 크레딧)
- Gemini : ~/.gemini/antigravity 의 요청 수 + Antigravity 사용량 화면의 한도 (한도는 Mac만)
- Muse   : Muse 사용량 화면의 한도 (Mac만)
"""
import argparse, glob, json, os, re, sqlite3, subprocess, sys, time
from datetime import datetime, timedelta, timezone
from pathlib import Path

HOME = os.path.expanduser("~")
STATE = os.path.join(HOME, ".ai-usage-dashboard")
PKG = "dev.aiusage.dashboard"
LABEL = "ai-usage-dashboard"
WINDOWS = sys.platform == "win32"
NO_WINDOW = 0x08000000 if WINDOWS else 0  # 윈도우에서 검은 창이 깜빡이지 않게
SERVICES = ["claude", "gpt", "gemini", "grok", "muse"]


def load_config():
    """설치할 때 만들어지는 config.json: serial, adb, claude, services"""
    with open(os.path.join(STATE, "config.json"), encoding="utf-8") as fh:
        return json.load(fh)


def iso(dt):
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z")


def parse_ts(v):
    if isinstance(v, (int, float)):
        return datetime.fromtimestamp(v / 1000 if v > 1e11 else v, timezone.utc)
    v = str(v).replace("Z", "+00:00")
    v = re.sub(r"\.(\d+)", lambda m: "." + m.group(1)[:6].ljust(6, "0"), v)  # Python 3.9는 소수점 3·6자리만 읽는다
    return datetime.fromisoformat(v)


def recent_files(pattern, since):
    for f in glob.glob(pattern, recursive=True):
        try:
            if datetime.fromtimestamp(os.path.getmtime(f), timezone.utc) >= since:
                yield f
        except OSError:
            pass


class Agg:
    """모델별 5시간·7일 합계와 일별 합계."""

    def __init__(self, now):
        self.now, self.cut5, self.cut7 = now, now - timedelta(hours=5), now - timedelta(days=7)
        self.w5, self.w7, self.daily = {}, {}, {}

    def add(self, ts, model, input=0, output=0, cache_read=0, cache_write=0, requests=1):
        if ts < self.cut7 or ts > self.now + timedelta(minutes=5):
            return
        rec = {"input": max(0, input), "output": max(0, output),
               "cache_read": max(0, cache_read), "cache_write": max(0, cache_write)}
        for w in [self.w7] + ([self.w5] if ts >= self.cut5 else []):
            a = w.setdefault(model, {"input": 0, "output": 0, "cache_read": 0, "cache_write": 0, "messages": 0})
            for k, v in rec.items():
                a[k] += v
            a["messages"] += requests
        day = ts.astimezone().strftime("%m-%d")
        d = self.daily.setdefault(day, {"total": 0, "messages": 0})
        d["total"] += sum(rec.values())
        d["messages"] += requests

    def dump(self):
        days = [(self.now.astimezone() - timedelta(days=i)).strftime("%m-%d") for i in range(6, -1, -1)]
        return {"window_5h": self.w5, "window_7d": self.w7,
                "daily": [dict(date=d, **self.daily.get(d, {"total": 0, "messages": 0})) for d in days]}


# ---------------- Claude ----------------
def claude(now, plan):
    ag, seen = Agg(now), set()
    for f in recent_files(f"{HOME}/.claude/projects/**/*.jsonl", ag.cut7):
        with open(f, encoding="utf-8", errors="replace") as fh:
            for line in fh:
                if '"usage"' not in line or '"assistant"' not in line:
                    continue
                try:
                    d = json.loads(line)
                    m = d.get("message") or {}
                    u = m["usage"]
                    if d.get("type") != "assistant" or (m.get("model") or "").startswith("<"):
                        continue
                    key = (m.get("id"), d.get("requestId"))
                    if key in seen:
                        continue
                    seen.add(key)
                    ag.add(parse_ts(d["timestamp"]), m.get("model") or "unknown",
                           u.get("input_tokens") or 0, u.get("output_tokens") or 0,
                           u.get("cache_read_input_tokens") or 0, u.get("cache_creation_input_tokens") or 0)
                except (ValueError, KeyError, TypeError):
                    continue
    limits = []
    limits += plan.get("limits", [])
    order = {"주간 · 전체 모델": 0, "5시간 한도": 1, "주간 · Fable": 2}
    limits.sort(key=lambda l: order.get(l["label"], 9))
    return {"id": "claude", "name": "Claude", "color": "#D97757",
            "plan": plan.get("plan", ""), "limits": limits,
            "limits_at": plan.get("captured_at"), "limits_source": "Claude Code /usage",
            "notes": [],
            "unit": "tokens", "usage": ag.dump(), "usage_source": "이 컴퓨터의 Claude Code 기록"}


# ---------------- GPT (Codex) ----------------
def gpt(now):
    ag = Agg(now)
    latest = None  # (ts, rate_limits)
    pats = [f"{HOME}/.codex/sessions/**/*.jsonl", f"{HOME}/.codex/archived_sessions/**/*.jsonl"]
    for pat in pats:
        for f in recent_files(pat, ag.cut7):
            model = "gpt"
            with open(f, encoding="utf-8", errors="replace") as fh:
                for line in fh:
                    if '"turn_context"' in line:
                        try:
                            model = json.loads(line)["payload"].get("model") or model
                        except (ValueError, KeyError):
                            pass
                        continue
                    if '"token_count"' not in line:
                        continue
                    try:
                        d = json.loads(line)
                        p = d["payload"]
                        if p.get("type") != "token_count":
                            continue
                        ts = parse_ts(d["timestamp"])
                        rl = p.get("rate_limits")
                        if rl and (latest is None or ts > latest[0]):
                            latest = (ts, rl)
                        u = (p.get("info") or {}).get("last_token_usage")
                        if u:
                            cached = u.get("cached_input_tokens") or 0
                            ag.add(ts, model, (u.get("input_tokens") or 0) - cached, u.get("output_tokens") or 0,
                                   cached, u.get("cache_write_input_tokens") or 0)
                    except (ValueError, KeyError, TypeError):
                        continue
    limits, notes, plan, at = [], [], "", None
    if latest:
        at, rl = latest
        plan = rl.get("plan_type") or ""
        for key in ("primary", "secondary"):
            w = rl.get(key)
            if not w:
                continue
            mins = w.get("window_minutes") or 0
            lab = "5시간 한도" if mins == 300 else "주간 한도" if mins == 10080 else f"{mins // 60}시간 한도"
            ra = w.get("resets_at")
            limits.append({"label": lab, "percent": w.get("used_percent"),
                           "resets_at": iso(parse_ts(ra)) if ra else None})
        cr = rl.get("credits") or {}
        if cr.get("unlimited"):
            notes.append("크레딧: 무제한")
        elif cr.get("balance") is not None:
            notes.append(f"크레딧 잔액: {float(cr['balance']):,.1f}")
        at = iso(at)
    return {"id": "gpt", "name": "GPT", "color": "#10A37F", "plan": plan, "limits": limits, "limits_at": at,
            "limits_source": "Codex 마지막 응답 시점", "notes": notes,
            "unit": "tokens", "usage": ag.dump(), "usage_source": "이 컴퓨터의 Codex 기록"}


# ---------------- Grok ----------------
def grok(now):
    ag = Agg(now)
    for f in recent_files(f"{HOME}/.grok/sessions/**/updates.jsonl", ag.cut7):
        with open(f, encoding="utf-8", errors="replace") as fh:
            for line in fh:
                if '"turn_completed"' not in line or '"modelUsage"' not in line:
                    continue
                try:
                    d = json.loads(line)
                    upd = d["params"]["update"]
                    ts = parse_ts(d.get("timestamp_us", 0) / 1e6 if d.get("timestamp_us") else d["timestamp"])
                    for model, u in (upd["usage"].get("modelUsage") or {}).items():
                        cached = u.get("cachedReadTokens") or 0
                        ag.add(ts, model, (u.get("inputTokens") or 0) - cached, u.get("outputTokens") or 0,
                               cached, u.get("cacheCreationTokens") or 0, u.get("modelCalls") or 1)
                except (ValueError, KeyError, TypeError):
                    continue
    limits, plan, at = [], "", None
    log = f"{HOME}/.grok/logs/unified.jsonl"
    if os.path.exists(log):
        last = None
        with open(log, encoding="utf-8", errors="replace") as fh:
            for line in fh:
                if "fetched credits config" in line:
                    last = line
        if last:
            try:
                d = json.loads(last)
                c = d["ctx"]["config"]
                plan = d["ctx"].get("subscriptionTier") or ""
                per = c.get("currentPeriod") or {}
                lab = "주간 크레딧" if "WEEKLY" in per.get("type", "") else "크레딧"
                end = per.get("end")
                limits.append({"label": lab, "percent": c.get("creditUsagePercent"),
                               "resets_at": iso(parse_ts(end)) if end else None})
                at = iso(parse_ts(d["ts"])) if d.get("ts") else None
            except (ValueError, KeyError, TypeError):
                pass
    return {"id": "grok", "name": "Grok", "color": "#A3A3A3", "plan": plan, "limits": limits, "limits_at": at,
            "limits_source": "Grok 앱이 마지막으로 받은 값", "notes": [],
            "unit": "tokens", "usage": ag.dump(), "usage_source": "이 컴퓨터의 Grok 기록"}


# ---------------- Gemini (Antigravity) ----------------
def _varint(b, i):
    r = s = 0
    while True:
        c = b[i]; i += 1; r |= (c & 0x7F) << s; s += 7
        if c < 0x80:
            return r, i


def _model_of(blob):
    """gen_metadata 프로토버프에서 필드 3.28(사용 모델 이름)을 꺼낸다."""
    def fields(b):
        i = 0
        while i < len(b):
            k, i = _varint(b, i)
            f, t = k >> 3, k & 7
            if t == 0:
                _, i = _varint(b, i)
            elif t == 2:
                n, i = _varint(b, i); yield f, b[i:i + n]; i += n
            elif t == 1:
                i += 8
            elif t == 5:
                i += 4
            else:
                return
    try:
        for f, v in fields(blob):
            if f == 3:
                for f2, v2 in fields(v):
                    if f2 == 28:
                        return v2.decode()
    except (IndexError, UnicodeDecodeError):
        pass
    return None


def gemini(now):
    ag = Agg(now)
    for db in recent_files(f"{HOME}/.gemini/antigravity/conversations/*.db", ag.cut7):
        ts = datetime.fromtimestamp(os.path.getmtime(db), timezone.utc)  # 대화 마지막 수정 시각으로 근사
        try:
            con = sqlite3.connect(Path(db).as_uri() + "?mode=ro", uri=True)
            rows = con.execute("select data from gen_metadata").fetchall()
            con.close()
        except sqlite3.Error:
            continue
        for (blob,) in rows:
            m = _model_of(blob) if blob else None
            if m:
                ag.add(ts, m)
    return {"id": "gemini", "name": "Gemini", "color": "#4C8DF6", "plan": "", "limits": [], "limits_at": None,
            "limits_source": "", "notes": ["한도 정보가 로컬에 남지 않습니다",
                                           "Antigravity 요청 수만 집계 (시각은 대화 마지막 수정 기준 근사)"],
            "unit": "requests", "usage": ag.dump(), "usage_source": "이 컴퓨터의 Antigravity 기록"}


def muse(now):
    return {"id": "muse", "name": "Muse", "color": "#C084FC", "plan": "", "limits": [], "limits_at": None,
            "limits_source": "", "notes": ["이 컴퓨터에서 Muse 사용량 기록을 찾지 못했습니다"],
            "unit": "tokens", "usage": Agg(now).dump(), "usage_source": ""}


def apply_snapshots(providers):
    """화면에서 읽어 저장해 둔 한도 스냅숏을 로컬 기록 위에 덮어쓴다 (Gemini·Muse처럼 로컬에 한도가 없는 서비스)."""
    for p in providers:
        f = os.path.join(STATE, f"snap_{p['id']}.json")
        if not os.path.exists(f):
            continue
        s = json.load(open(f))
        if s.get("plan"):
            p["plan"] = s["plan"]
        p["limits"] = s.get("limits", [])
        p["limits_at"] = s.get("captured_at")
        p["limits_source"] = s.get("source", "앱 화면에서 읽음")
        keep = [n for n in p.get("notes", []) if "찾지 못했" not in n and "남지 않습니다" not in n]
        p["notes"] = s.get("notes", []) + keep


CONNECT = {  # 설정 화면에 보여 줄 연결 방법
    "claude": ("Claude Code 사용량 조회", "자동으로 갱신됩니다. 토큰을 쓰지 않습니다."),
    "gpt": ("Codex 사용 기록", "컴퓨터에서 Codex를 쓰면 한도가 갱신됩니다."),
    "gemini": ("Antigravity 사용량 화면", "약 30분마다 자동으로 읽습니다. Mac에 앱이 켜져 있어야 합니다."),
    "grok": ("Grok 사용 기록", "컴퓨터에서 Grok을 쓰면 한도가 갱신됩니다."),
    "muse": ("Muse 사용량 화면", "약 30분마다 자동으로 읽습니다. Mac에 앱이 켜져 있어야 합니다."),
}


APPREAD = LABEL + ".appread"  # 손쉬운 사용 권한을 applimits 하나에만 주려고 따로 띄운다
APPREAD_EVERY = 25 * 60


def read_apps(errs, services):
    """Antigravity·Muse 사용량 화면을 앱 뒤에서 읽어 스냅숏을 남긴다. 25분에 한 번, 또는 새로 고침 요청 때만."""
    out, flag = os.path.join(STATE, "app_limits.json"), os.path.join(STATE, "refresh_requested")
    before = os.path.getmtime(out) if os.path.exists(out) else 0
    if not os.path.exists(flag) and time.time() - before < APPREAD_EVERY:
        return False
    if os.path.exists(flag):
        os.remove(flag)
    subprocess.run(["launchctl", "kickstart", f"gui/{os.getuid()}/{APPREAD}"], capture_output=True)
    end = time.time() + 75
    while time.time() < end and (os.path.getmtime(out) if os.path.exists(out) else 0) <= before:
        time.sleep(0.5)
    data = json.load(open(out)) if os.path.exists(out) and os.path.getmtime(out) > before else {}
    import app_parse as parse
    now = datetime.now(timezone.utc)
    for pid, fn in (("gemini", parse.gemini), ("muse", parse.muse)):
        if pid not in services:
            continue
        d = data.get(pid) or {"error": "읽기 도구가 응답하지 않음"}
        snap = fn(d["texts"], now, iso) if "texts" in d else None
        if not snap:
            errs[pid] = d.get("error") or "화면에서 한도를 찾지 못함"
            print(f"  {pid} 한도: 건너뜀 — {errs[pid]} (이전 값 유지)")
            continue
        errs.pop(pid, None)
        snap["captured_at"] = iso(now)
        path = os.path.join(STATE, f"snap_{pid}.json")
        if not snap.get("plan") and os.path.exists(path):
            snap["plan"] = json.load(open(path)).get("plan", "")
        json.dump(snap, open(path, "w"), ensure_ascii=False)
        print(f"  {pid} 한도: " + ", ".join(f"{l['label']} {l['percent']:g}%" for l in snap["limits"]))
    return True


def add_connection(providers):
    try:
        errs = json.load(open(os.path.join(STATE, "limit_errors.json")))
    except (OSError, ValueError):
        errs = {}
    for p in providers:
        how, guide = CONNECT.get(p["id"], ("", ""))
        if WINDOWS and p["id"] == "gemini":
            how, guide = "Antigravity 요청 기록", "윈도우에서는 요청 수만 집계합니다. 한도는 Mac에서만 읽습니다."
        p["connection"] = {"how": how, "guide": guide, "error": bool(errs.get(p["id"]))}


def send(cfg, path):
    dst = f"/sdcard/Android/data/{PKG}/files/usage.json"
    adb = [cfg["adb"], "-s", cfg["serial"]]
    try:
        for cmd in (["shell", "mkdir", "-p", os.path.dirname(dst)], ["push", path, dst + ".tmp"],
                    ["shell", "mv", dst + ".tmp", dst]):  # 앱이 반쪽 파일을 읽지 않게 이름을 바꿔 넣는다
            subprocess.run(adb + cmd, check=True, capture_output=True, text=True, encoding="utf-8",
                           errors="replace", timeout=20, creationflags=NO_WINDOW)
        print("폰으로 전송")
        return True
    except (subprocess.SubprocessError, OSError) as e:
        why = (getattr(e, "stderr", "") or str(e)).strip().splitlines()
        print("폰 전송 실패:", why[-1] if why else "연결을 확인하세요")
        return False


def finish(cfg, now, providers, push):
    apply_snapshots(providers)
    add_connection(providers)
    path = os.path.join(STATE, "usage.json")
    with open(path, "w", encoding="utf-8") as fh:
        json.dump({"schema": "AI_USAGE_DASHBOARD_V1", "generated_at": iso(now), "providers": providers}, fh, ensure_ascii=False)
    return send(cfg, path) if push else True


def read_json(path):
    try:
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return {}


def write_json(path, data):
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(data, fh, ensure_ascii=False)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--apps", action="store_true", help="Antigravity·Muse 한도도 읽는다 (정기 작업용)")
    ap.add_argument("--no-push", action="store_true", help="폰으로 보내지 않는다")
    a = ap.parse_args()
    cfg = load_config()
    for log in glob.glob(os.path.join(STATE, "*.log")):  # 기록 파일이 끝없이 커지지 않게
        if os.path.getsize(log) > 1_000_000:
            os.truncate(log, 0)
    services = [s for s in SERVICES if s in cfg["services"]]
    print(datetime.now().strftime("== %Y-%m-%d %H:%M:%S"))
    err_path, plan_path = os.path.join(STATE, "limit_errors.json"), os.path.join(STATE, "claude_plan.json")
    errs, plan = read_json(err_path), read_json(plan_path)
    if "claude" in services:
        try:
            import claude_usage
            plan = {"plan": claude_usage.plan(cfg["claude"]) or plan.get("plan", ""),
                    "limits": claude_usage.read(cfg["claude"]), "captured_at": iso(datetime.now(timezone.utc))}
            write_json(plan_path, plan)
            errs.pop("claude", None)
        except Exception as e:  # 한도를 못 읽어도 나머지는 계속한다
            errs["claude"] = str(e)
            print("  claude 한도: 건너뜀 —", e, "(이전 값 유지)")
    write_json(err_path, errs)

    now, providers = datetime.now(timezone.utc), []
    collect = {"claude": lambda: claude(now, plan), "gpt": lambda: gpt(now), "gemini": lambda: gemini(now),
               "grok": lambda: grok(now), "muse": lambda: muse(now)}
    for sid in services:
        try:
            providers.append(collect[sid]())
        except Exception as e:  # 한 서비스 실패가 전체를 막지 않게
            print("집계 실패:", sid, e, file=sys.stderr)
    ok = finish(cfg, now, providers, not a.no_push)
    for p in providers:
        print(f"  {p['name']:7s}", ", ".join(f"{l['label']} {l['percent']}%" for l in p["limits"]) or "한도 없음")
    if a.apps and not WINDOWS and {"gemini", "muse"} & set(services) and read_apps(errs, services):
        write_json(err_path, errs)  # 앱 화면은 수십 초 걸릴 수 있어 먼저 보낸 뒤 이어서 갱신한다
        ok = finish(cfg, datetime.now(timezone.utc), providers, not a.no_push)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
