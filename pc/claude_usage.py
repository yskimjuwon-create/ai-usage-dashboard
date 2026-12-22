"""Claude 한도를 `claude -p /usage`로 읽는다. 모델을 부르지 않아 토큰·비용이 0이고 창도 열지 않는다."""
import json
import re
import subprocess
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from collect import NO_WINDOW, STATE

LABELS = {"Current session": "5시간 한도", "Current week (all models)": "주간 · 전체 모델", "Current week (Fable)": "주간 · Fable"}


def reset_time(text, now):
    """'Dec 22 at 4:40pm (Asia/Seoul)' → UTC. 연도가 없으므로 지금과 가장 가까운 해를 고른다."""
    m = re.match(r"(\w{3}) (\d+) at (\d+)(?::(\d+))?(am|pm) \(([^)]+)\)", text)
    if not m:
        return None
    mon, day, h, mi, ap, tz = m.groups()
    hour = int(h) % 12 + (12 if ap == "pm" else 0)
    try:
        zone = ZoneInfo(tz)
    except Exception:  # 윈도우 Python에는 시간대 목록이 없다. Claude는 이 컴퓨터의 시간대로 알려 준다
        zone = datetime.now().astimezone().tzinfo
    base = now.astimezone(zone)
    month = datetime.strptime(mon, "%b").month
    cands = [datetime(y, month, int(day), hour, int(mi or 0), tzinfo=zone) for y in (base.year - 1, base.year, base.year + 1)]
    return min(cands, key=lambda d: abs(d - base)).astimezone(timezone.utc)


def parse(result, now=None):
    now = now or datetime.now(timezone.utc)
    out = []
    for line in result.splitlines():
        m = re.match(r"(Current [^:]+): (\d+(?:\.\d+)?)% used(.*)", line)
        if not m:
            continue
        label = LABELS.get(m.group(1)) or re.sub(r"^Current week \((.+)\)$", r"주간 · \1", m.group(1))
        r = re.search(r"resets (.+)$", m.group(3))
        t = reset_time(r.group(1), now) if r else None
        out.append({"label": label, "percent": float(m.group(2)),
                    "resets_at": t.strftime("%Y-%m-%dT%H:%M:%S.000Z") if t else None})
    return out


def _run(claude, *args):
    return subprocess.run([claude, *args], capture_output=True, text=True, encoding="utf-8", errors="replace",
                          timeout=45, stdin=subprocess.DEVNULL, cwd=STATE, creationflags=NO_WINDOW).stdout


def plan(claude):
    """요금제 이름만 꺼낸다. 함께 나오는 계정 정보는 쓰지도 저장하지도 않는다."""
    try:
        return (json.loads(_run(claude, "auth", "status", "--json")).get("subscriptionType") or "").capitalize()
    except (OSError, ValueError, subprocess.SubprocessError):
        return ""


def read(claude):
    d = json.loads(_run(claude, "-p", "/usage", "--output-format", "json", "--no-session-persistence", "--strict-mcp-config"))
    limits = [] if d.get("is_error") else parse(d.get("result", ""))
    if not limits:
        raise RuntimeError("claude /usage에서 구독 한도를 찾지 못함")
    return limits
