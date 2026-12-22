"""폰의 '새로 고침' 버튼을 기다렸다가 수집을 바로 한 번 실행한다.

앱이 남긴 로그 한 줄(AiUsageRefresh)을 USB(adb)로 읽는다. 폰 앱에는 네트워크 권한이 없다.
- Mac     : 10분 수집은 launchd가 맡고, 여기서는 그 작업을 깨우기만 한다.
- 윈도우  : 로그인할 때 이 프로그램 하나만 켜지고, 10분 수집도 여기서 한다.
"""
import os
import re
import subprocess
import sys
import threading
import time

from collect import LABEL, NO_WINDOW, STATE, WINDOWS, load_config

BUSY = threading.Lock()


def log(*parts):
    line = " ".join([time.strftime("%Y-%m-%d %H:%M:%S"), *map(str, parts)])
    if WINDOWS:  # 창 없이 돌 때는 표준 출력이 없다
        with open(os.path.join(STATE, "refresh.log"), "a", encoding="utf-8") as fh:
            fh.write(line + "\n")
    else:
        print(line, flush=True)


def collect_now():
    if not WINDOWS:
        open(os.path.join(STATE, "refresh_requested"), "w").close()  # 앱 화면도 지금 읽으라는 표시
        return subprocess.run(["launchctl", "kickstart", f"gui/{os.getuid()}/{LABEL}.collect"], capture_output=True).returncode
    with BUSY, open(os.path.join(STATE, "collect.log"), "a", encoding="utf-8") as out:
        here = os.path.dirname(os.path.abspath(__file__))
        return subprocess.run([sys.executable, "-X", "utf8", os.path.join(here, "collect.py")], stdout=out,
                              stderr=out, stdin=subprocess.DEVNULL, creationflags=NO_WINDOW).returncode


def every_10_minutes():
    while True:
        try:
            collect_now()
        except Exception as e:  # 한 번 실패해도 계속 돈다
            log("수집 실패:", e)
        time.sleep(600)


def watch(adb):
    last = 0
    while True:
        try:
            subprocess.run(adb + ["wait-for-device"], creationflags=NO_WINDOW, stdin=subprocess.DEVNULL, capture_output=True)
            p = subprocess.Popen(adb + ["logcat", "-T", "1", "-s", "AiUsageRefresh:I"], stdout=subprocess.PIPE,
                                 stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL, text=True, encoding="utf-8",
                                 errors="replace", creationflags=NO_WINDOW)
            for line in p.stdout:
                m = re.search(r"AiUsageRefresh: request (\d+)", line)
                if not m or int(m.group(1)) <= last:
                    continue
                last = int(m.group(1))
                if abs(time.time() * 1000 - last) > 90_000:
                    continue  # 다시 연결했을 때 나오는 지난 요청
                log("새로 고침 요청 → 수집", collect_now())
            p.wait()
        except Exception as e:
            log("다시 연결합니다:", e)
        time.sleep(5)


if __name__ == "__main__":
    cfg = load_config()
    if WINDOWS:
        threading.Thread(target=every_10_minutes, daemon=True).start()
    watch([cfg["adb"], "-s", cfg["serial"]])
