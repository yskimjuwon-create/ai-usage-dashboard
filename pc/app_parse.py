"""applimits가 남긴 글자(순서대로)에서 한도를 뽑는다. 못 찾으면 None → 이전 값을 유지한다."""
import re
from datetime import timedelta


def _after(texts, label, start=0):
    """label 뒤 네 칸 안의 첫 % 값과 그 사이 설명."""
    for i in range(start, len(texts)):
        if texts[i].startswith(label):
            for j in range(i, min(i + 5, len(texts))):
                m = re.search(r"(\d+(?:\.\d+)?)\s*%", texts[j])
                if m:
                    return float(m.group(1)), " ".join(texts[i:j + 1])
            return None, ""
    return None, ""


def gemini(texts, now, iso):
    cut = next((i for i, t in enumerate(texts) if t.startswith("Claude and GPT")), len(texts))
    own, other = texts[:cut], texts[cut:]
    limits = []
    for lab, name in (("Weekly Limit Remaining", "주간 한도"), ("Five Hour Limit Remaining", "5시간 한도")):
        rem, desc = _after(own, lab)
        if rem is None:
            continue
        m = re.search(r"refresh in ([^.]+)", desc)
        d = timedelta()
        for n, u in re.findall(r"(\d+)\s*(day|hour|minute)", m.group(1) if m else ""):
            d += timedelta(**{u + "s": int(n)})
        limits.append({"label": name, "percent": round(100 - rem, 1), "resets_at": iso(now + d) if d else None})
    if not limits or limits[0]["label"] != "주간 한도":
        return None
    snap = {"provider": "gemini", "source": "Antigravity 사용량 화면", "limits": limits, "notes": []}
    rem, _ = _after(other, "Weekly Limit Remaining")
    if rem is not None:
        snap["notes"].append(f"Antigravity 안 Claude·GPT 주간 한도: {rem:g}% 남음")
    plan = re.search(r"Your plan: (?:Google )?(.+)", " ".join(texts[:1]))
    if plan:
        snap["plan"] = plan.group(1)
    return snap


def muse(texts, now, iso):
    if not texts or not texts[0].endswith("요금제"):
        return None
    cut = next((i for i, t in enumerate(texts) if t.startswith("추가 토큰")), len(texts))
    used, _ = _after(texts[:cut], texts[0])
    if used is None:
        return None
    m = re.search(r"(\d+)월\s*(\d+)일", " ".join(texts[:cut]))
    limits = [{"label": "주간 한도", "percent": used, "resets_at": None,
               "resets_text": f"{m.group(1)}/{m.group(2)} 재설정" if m else ""}]
    extra, desc = _after(texts, "추가 토큰")
    if extra is not None:
        limits.append({"label": "추가 토큰", "percent": extra, "resets_at": None, "resets_text": ""})
    left = re.search(r"토큰\s*([\d.,]+\s*[억만천]?\s*개)\s*남음", desc)
    return {"provider": "muse", "plan": texts[0].replace("요금제", "").strip(), "source": "Muse 사용량 화면",
            "limits": limits, "notes": [f"추가 토큰 {left.group(1)} 남음"] if left else []}
