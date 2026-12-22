"""설치·제거. install.sh / install.cmd 와 uninstall.sh / uninstall.cmd 가 부른다."""
import argparse
import hashlib
import os
import plistlib
import shutil
import subprocess
import sys
import time

from collect import HOME, LABEL, NO_WINDOW, PKG, SERVICES, STATE, WINDOWS, load_config, write_json

SRC = os.path.dirname(os.path.abspath(__file__))
APK = os.path.join(os.path.dirname(SRC), "dist", "ai-usage-dashboard.apk")
APP = os.path.join(STATE, "app")  # 데스크탑·문서 폴더 접근 권한 문제를 피하려고 실행 파일을 여기로 복사한다
AGENTS = os.path.join(HOME, "Library/LaunchAgents")
JOBS = ("collect", "refresh", "appread")
FILES = ("collect.py", "claude_usage.py", "app_parse.py", "refresh_watch.py")
RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
NAMES = {"claude": "Claude", "gpt": "GPT (Codex)", "gemini": "Gemini (Antigravity)", "grok": "Grok", "muse": "Muse"}


def stop(msg):
    sys.exit("\n중단: " + msg)


def first(*paths):
    return next((p for p in paths if p and os.path.exists(p)), None)


def run(cmd, **kw):
    return subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", creationflags=NO_WINDOW, **kw)


def find_adb():
    if WINDOWS:
        local = os.environ.get("LOCALAPPDATA", "")
        return first(shutil.which("adb"), os.path.join(local, r"Android\Sdk\platform-tools\adb.exe"),
                     os.path.join(local, r"Microsoft\WinGet\Links\adb.exe"))
    sdk = os.environ.get("ANDROID_HOME") or os.path.join(HOME, "Library/Android/sdk")
    return first(shutil.which("adb"), os.path.join(sdk, "platform-tools/adb"), "/opt/homebrew/bin/adb", "/usr/local/bin/adb")


def find_claude():
    return first(shutil.which("claude"), os.path.join(HOME, ".local/bin/claude.exe"), os.path.join(HOME, ".local/bin/claude"), "/opt/homebrew/bin/claude", "/usr/local/bin/claude")


def has_app(name):
    return first(f"/Applications/{name}.app", os.path.join(HOME, f"Applications/{name}.app")) is not None


def detect_services():
    found = {"claude": find_claude() is not None, "gpt": os.path.isdir(os.path.join(HOME, ".codex")),
             "gemini": has_app("Antigravity"), "grok": os.path.isdir(os.path.join(HOME, ".grok")), "muse": has_app("Muse")}
    if WINDOWS:
        found["gemini"] = os.path.isdir(os.path.join(HOME, ".gemini", "antigravity"))
    return [s for s in SERVICES if found[s]]


def parse_devices(text):
    """`adb devices -l` 출력 → [(일련번호, 상태, 모델)]"""
    out = []
    for line in text.splitlines()[1:]:
        f = line.split()
        if len(f) >= 2:
            out.append((f[0], f[1], next((x[6:] for x in f if x.startswith("model:")), "?")))
    return out


def pick_device(adb, serial):
    devs = parse_devices(run([adb, "devices", "-l"], timeout=60).stdout)
    if serial:
        devs = [d for d in devs if d[0] == serial]
    ready = [d for d in devs if d[1] == "device"]
    if not ready:
        if any(d[1] == "unauthorized" for d in devs):
            stop("폰 화면의 'USB 디버깅을 허용하시겠습니까?'에서 허용을 누른 뒤 다시 실행하세요.")
        stop("폰을 찾지 못했습니다. USB 디버깅을 켜고 케이블로 연결한 뒤 다시 실행하세요.")
    if len(ready) == 1:
        return ready[0]
    print("\n연결된 기기가 여러 대입니다.")
    for i, d in enumerate(ready, 1):
        print(f"  {i}) {d[2]}  ({d[0]})")
    if not sys.stdin.isatty():
        stop("--serial 일련번호 로 설치할 폰을 정해 주세요.")
    n = input("설치할 폰 번호: ").strip()
    if not n.isdigit() or not 1 <= int(n) <= len(ready):
        stop("번호를 잘못 골랐습니다.")
    return ready[int(n) - 1]


def build_reader():
    """Antigravity·Muse를 읽는 도구. 다시 빌드하면 권한이 풀리므로 소스가 바뀐 때만 빌드한다. 새로 빌드하면 True."""
    src, out, mark = os.path.join(SRC, "applimits.swift"), os.path.join(APP, "applimits"), os.path.join(APP, "applimits.sha256")
    digest = hashlib.sha256(open(src, "rb").read()).hexdigest()
    if os.path.exists(out) and os.path.exists(mark) and open(mark).read() == digest:
        return False
    if subprocess.run(["xcode-select", "-p"], capture_output=True).returncode != 0:
        stop("Gemini·Muse를 읽으려면 Xcode 명령줄 도구가 필요합니다. `xcode-select --install` 후 다시 실행하거나 "
             "--services 로 두 서비스를 빼 주세요.")
    r = subprocess.run(["xcrun", "swiftc", "-O", "-o", out, src], capture_output=True, text=True)
    if r.returncode != 0:
        stop("읽기 도구를 빌드하지 못했습니다.\n" + r.stderr[-1500:])
    with open(mark, "w") as fh:
        fh.write(digest)
    prompted = os.path.join(STATE, ".ax_prompted")
    if os.path.exists(prompted):
        os.remove(prompted)
    return True


def launchctl(*args):
    return subprocess.run(["launchctl", *args], capture_output=True, text=True)


def win_stop():
    """이 프로그램이 켜 둔 수집기만 찾아 끈다."""
    script = ("Get-CimInstance Win32_Process | Where-Object { $_.Name -like 'python*' -and $_.CommandLine -like '*"
              + os.path.join(APP, "refresh_watch.py") + "*' } | ForEach-Object { taskkill /T /F /PID $_.ProcessId }")
    run(["powershell", "-NoProfile", "-Command", script], timeout=60)
    time.sleep(1)


def win_command():
    exe = os.path.join(os.path.dirname(sys.executable), "pythonw.exe")
    return [exe if os.path.exists(exe) else sys.executable, "-X", "utf8", os.path.join(APP, "refresh_watch.py")]


def win_unload():
    import winreg
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as k:
        try:
            winreg.DeleteValue(k, LABEL)
        except FileNotFoundError:
            pass
    win_stop()


def win_load():
    import winreg
    cmd = win_command()
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as k:
        winreg.SetValueEx(k, LABEL, 0, winreg.REG_SZ, subprocess.list2cmdline(cmd))  # 로그인할 때 자동 실행 (관리자 권한 불필요)
    subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                     cwd=STATE, creationflags=NO_WINDOW | subprocess.CREATE_NEW_PROCESS_GROUP)


def unload():
    if WINDOWS:
        return win_unload()
    dom = f"gui/{os.getuid()}"
    for j in JOBS:
        launchctl("bootout", f"{dom}/{LABEL}.{j}")
        path = os.path.join(AGENTS, f"{LABEL}.{j}.plist")
        if os.path.exists(path):
            os.remove(path)


def load(services):
    if WINDOWS:
        return win_load()
    log = os.path.join(STATE, "{}.log")
    py = [sys.executable, "-u"]
    jobs = {"collect": {"ProgramArguments": py + [os.path.join(APP, "collect.py"), "--apps"], "StartInterval": 600,
                        "RunAtLoad": True, "LowPriorityIO": True, "Nice": 10},
            "refresh": {"ProgramArguments": py + [os.path.join(APP, "refresh_watch.py")], "RunAtLoad": True, "KeepAlive": True}}
    if {"gemini", "muse"} & set(services):
        jobs = {"appread": {"ProgramArguments": [os.path.join(APP, "applimits")]}, **jobs}
    os.makedirs(AGENTS, exist_ok=True)
    for j, d in jobs.items():
        path = os.path.join(AGENTS, f"{LABEL}.{j}.plist")
        with open(path, "wb") as fh:
            plistlib.dump({"Label": f"{LABEL}.{j}", "StandardOutPath": log.format(j), "StandardErrorPath": log.format(j),
                           "EnvironmentVariables": {"LANG": "ko_KR.UTF-8"}, **d}, fh)
        for _ in range(10):  # 방금 내린 작업이 정리될 때까지 잠깐 기다린다
            r = launchctl("bootstrap", f"gui/{os.getuid()}", path)
            if r.returncode == 0:
                break
            time.sleep(0.5)
        else:
            stop(f"자동 실행을 등록하지 못했습니다 ({j}): {r.stderr.strip()}")


def install(a):
    if sys.platform not in ("darwin", "win32"):
        stop("Mac과 윈도우에서만 설치할 수 있습니다.")
    if sys.version_info < (3, 9):
        stop("Python 3.9 이상이 필요합니다.")
    adb = find_adb()
    if not adb:
        how = "winget install Google.PlatformTools" if WINDOWS else "brew install --cask android-platform-tools"
        stop(f"adb가 없습니다. `{how}` 로 설치하고 새 창에서 다시 실행하세요.")
    services = a.services.split(",") if a.services else detect_services()
    bad = [s for s in services if s not in SERVICES]
    if bad:
        stop(f"모르는 서비스: {', '.join(bad)} (가능: {', '.join(SERVICES)})")
    if WINDOWS and "muse" in services:
        stop("Muse는 Mac에서만 읽을 수 있습니다. --services 에서 빼 주세요.")
    if not services:
        stop("이 컴퓨터에서 지원하는 AI 서비스를 찾지 못했습니다.")
    claude = find_claude()
    if "claude" in services and not claude:
        stop("Claude Code가 없습니다. 설치하거나 --services 에서 claude를 빼 주세요.")
    serial, _, model = pick_device(adb, a.serial)
    print(f"폰: {model}\n서비스: {', '.join(NAMES[s] for s in services)}")

    if WINDOWS:
        win_stop()
    os.makedirs(APP, exist_ok=True)
    os.chmod(STATE, 0o700)
    for f in FILES:
        shutil.copy2(os.path.join(SRC, f), APP)
    new_reader = build_reader() if not WINDOWS and {"gemini", "muse"} & set(services) else False
    r = run([adb, "-s", serial, "install", "-r", APK], timeout=120)
    if r.returncode != 0:
        stop("폰에 앱을 설치하지 못했습니다.\n" + (r.stderr or r.stdout).strip())
    print("앱 설치 완료")
    write_json(os.path.join(STATE, "config.json"), {"serial": serial, "adb": adb, "claude": claude, "services": services})
    unload()
    usage, before = os.path.join(STATE, "usage.json"), time.time()
    load(services)
    print("첫 집계 중… (기록이 많으면 1분쯤 걸립니다)")
    while time.time() - before < 120 and not (os.path.exists(usage) and os.path.getmtime(usage) > before):
        time.sleep(1)
    if not (os.path.exists(usage) and os.path.getmtime(usage) > before):
        stop(f"첫 집계가 끝나지 않았습니다. {STATE}/collect.log 를 확인하세요.")
    time.sleep(2)
    run([adb, "-s", serial, "shell", "am", "start", "-n", f"{PKG}/.MainActivity"], timeout=30)
    print("\n설치가 끝났습니다. 폰에서 'AI 사용량' 앱을 확인하세요.")
    if new_reader:
        print("\n남은 일 하나: 시스템 설정 > 개인정보 보호 및 보안 > 손쉬운 사용에서 'applimits'를 켜 주세요."
              f"\n목록에 없으면 +를 누르고 {APP}/applimits 를 추가하세요. (Gemini·Muse 한도를 읽는 데만 씁니다)")


def uninstall(a):
    cfg_path = os.path.join(STATE, "config.json")
    unload()
    print("자동 실행을 껐습니다.")
    if os.path.exists(cfg_path):
        cfg = load_config()
        r = run([cfg["adb"], "-s", cfg["serial"], "uninstall", PKG], timeout=60)
        print("폰에서 앱을 지웠습니다." if r.returncode == 0 else "폰의 앱은 지우지 못했습니다. 폰에서 직접 지워 주세요.")
    if os.path.isdir(STATE):
        shutil.rmtree(STATE)
        print(f"{STATE} 를 지웠습니다.")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(prog="install / uninstall")
    ap.add_argument("action", choices=["install", "uninstall"])
    ap.add_argument("--serial", help="기기가 여러 대일 때 설치할 폰의 일련번호 (adb devices)")
    ap.add_argument("--services", help="보여 줄 서비스. 예: claude,gpt (기본: 이 컴퓨터에서 찾은 것 모두)")
    args = ap.parse_args()
    (install if args.action == "install" else uninstall)(args)
