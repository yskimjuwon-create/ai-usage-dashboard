# AI 사용량 대시보드

안 쓰는 안드로이드 폰을 **AI 구독 사용량 전광판**으로 바꿔 줍니다. Claude, GPT(Codex), Gemini(Antigravity), Grok, Muse의 주간·5시간 한도가 얼마나 남았는지 한 화면에 보여 주고, 10분마다 스스로 갱신합니다.

![대시보드 화면 (예시 값)](docs/screen.png)

> **시험판입니다.** 써 보시고 안 되는 점을 [Issues](../../issues)에 남겨 주세요.

*English: a landscape Android dashboard for your AI subscription limits. A small collector on your Mac or Windows PC reads local usage records and sends them to the phone over USB. The UI and this guide are in Korean for now.*

## 어떻게 동작하나요

컴퓨터가 자기 안에 있는 사용 기록을 모아 USB로 폰에 보내고, 폰은 그 값을 그리기만 합니다.

- **AI 토큰을 쓰지 않습니다.** 모델을 부르지 않습니다.
- **수집한 값은 컴퓨터와 폰 밖으로 보내지 않습니다.** 서버가 없고, 폰 앱에는 인터넷 권한이 없습니다. 한도를 새로 읽을 때 각 AI 앱이 자기 서버에 묻는 것은 평소 사용할 때와 같습니다.
- **비밀번호와 로그인 토큰 파일을 열지 않습니다.**

## 무엇을 보여 주나요

| 서비스 | Mac | 윈도우 | 갱신되는 때 |
|---|---|---|---|
| Claude | 한도 + 토큰 | 한도 + 토큰 | 10분마다 |
| GPT (Codex) | 한도 + 토큰 | 한도 + 토큰 | 그 컴퓨터에서 Codex를 쓸 때 |
| Grok | 크레딧 + 토큰 | 크레딧 + 토큰 | 그 컴퓨터에서 Grok을 쓸 때 |
| Gemini (Antigravity) | 한도 + 요청 수 | 요청 수만 | 약 30분마다 |
| Muse | 한도 | 지원 안 함 | 약 30분마다 |

- 그 컴퓨터에서 쓴 양만 셉니다. ChatGPT나 Claude를 웹에서만 쓰면 토큰 수가 나오지 않습니다.
- GPT와 Grok의 한도는 마지막으로 썼을 때의 값입니다. 화면에 "한도 기준 n분 전"으로 표시됩니다.
- Muse는 한국어 화면, Antigravity는 영어 화면만 읽습니다.

## 준비물

- Mac 또는 윈도우 컴퓨터, Python 3.9 이상
- 안드로이드 9 이상 폰과 **데이터 전송이 되는** USB 케이블
- 위 서비스 중 하나 이상. Claude는 [Claude Code](https://code.claude.com) 설치와 로그인이 필요합니다.

## 설치

### 1. 폰에서 USB 디버깅 켜기

1. 설정 → 휴대전화 정보 → 소프트웨어 정보에서 **빌드번호를 7번** 누릅니다.
2. 설정 → 개발자 옵션에서 **USB 디버깅**을 켭니다.
3. 컴퓨터에 연결하고, 폰에 뜨는 "USB 디버깅을 허용하시겠습니까?"에서 **허용**을 누릅니다.

USB 디버깅이 켜진 폰은 연결된 컴퓨터가 조작할 수 있습니다. 내 컴퓨터에만 허용해 주세요.

### 2. 컴퓨터에 설치하기

이 페이지의 **Code → Download ZIP**으로 내려받아 압축을 풉니다.

**Mac** — 터미널에서

```bash
brew install --cask android-platform-tools
```

압축을 푼 폴더로 이동한 뒤

```bash
./install.sh
```

**윈도우** — PowerShell에서

```powershell
winget install Google.PlatformTools
```

그다음 압축을 푼 폴더의 **`install.cmd`를 더블클릭**합니다. Python이 없다면 먼저 `winget install Python.Python.3.12`로 설치하세요.

컴퓨터에 있는 AI 서비스를 스스로 찾아 폰에 앱을 설치하고, 자동 실행까지 등록합니다. 관리자 권한은 필요 없습니다.

### 3. Mac에서 Gemini·Muse를 볼 때만

시스템 설정 → 개인정보 보호 및 보안 → **손쉬운 사용**에서 `applimits`를 켭니다.

이 권한은 원래 다른 앱의 버튼을 누를 수 있는 강한 권한입니다. `applimits`는 두 앱의 사용량 화면을 열고, 읽고, 닫는 일만 하며 소스는 [`pc/applimits.swift`](pc/applimits.swift)에 있습니다. 약 30분마다 그 앱에 설정 창이 잠깐 떴다 사라지고, 그 앱을 쓰는 중이면 건너뜁니다. 꺼림칙하면 아래처럼 두 서비스를 빼고 설치하세요.

## 설치 옵션

```bash
./install.sh --services claude,gpt
```

- `--services` 보여 줄 서비스: `claude`, `gpt`, `gemini`, `grok`, `muse`
- `--serial` 기기가 여러 대일 때 설치할 폰 (`adb devices`로 확인)

윈도우는 `install.cmd --services claude,gpt`처럼 씁니다. 설정을 바꾸려면 다시 설치하면 됩니다.

## 폰 앱 사용법

- **새로 고침** 지금 바로 다시 읽습니다. 10~20초 걸립니다.
- **설정** 서비스별 연결 상태를 보고, 화면에 표시할지 켜고 끕니다. 화면을 계속 켜 두는 버튼도 여기 있습니다.
- 색은 70%부터 노랑, 90%부터 빨강입니다.

## 안 될 때

| 증상 | 해결 |
|---|---|
| 폰을 찾지 못했다고 나옴 | 케이블이 충전 전용인지 확인하고, 폰에서 USB 디버깅을 허용하세요. |
| "컴퓨터 응답 없음" | USB 연결과 컴퓨터 잠자기 상태를 확인하세요. |
| Claude 한도가 안 나옴 | 터미널에서 `claude -p "/usage"`가 되는지 확인하세요. 구독 계정에서만 한도가 나옵니다. |
| Gemini·Muse가 "확인 필요" | 앱이 켜져 있는지, `applimits` 권한이 켜져 있는지 확인하세요. |

기록은 컴퓨터의 `~/.ai-usage-dashboard/collect.log`에 있습니다. Issues에 붙일 때는 개인정보가 없는지 먼저 확인해 주세요.

## 제거

Mac은 `./uninstall.sh`, 윈도우는 `uninstall.cmd`를 실행합니다. 자동 실행, 폰 앱, 저장된 기록을 모두 지웁니다. 손쉬운 사용 목록의 `applimits`는 직접 지워 주세요.

## 어디까지 시험했나요

- **Mac:** 갤럭시 노트 FE(안드로이드 9)로 Claude·GPT·Grok의 설치, 갱신, 새로 고침, 제거를 확인했습니다. Gemini·Muse 읽기는 같은 코드의 개발판에서 확인했습니다.
- **윈도우 11:** GPT로 설치, 자동 갱신, 새로 고침, 제거를 확인했습니다. **실제 폰을 연결한 시험과 Claude·Grok은 아직 못 했습니다.**
- 안드로이드 10 이상은 아직 시험하지 못했습니다.

각 서비스가 앱 화면이나 기록 형식을 바꾸면 그 서비스 칸이 멈출 수 있습니다. 이 프로그램은 Anthropic, OpenAI, Google, xAI, Meta와 관계없는 개인 제작물입니다.

## 직접 빌드하기

폰 앱은 `dist/ai-usage-dashboard.apk`에 들어 있습니다. 직접 빌드하려면 JDK 11 이상과 Android SDK(build-tools 35.0.0, platforms;android-35)를 준비하고 `android/build.sh`를 실행하세요. 빌드한 컴퓨터가 바뀌면 서명이 달라지므로 기존 앱을 먼저 지워야 합니다.

시험은 이렇게 실행합니다.

```bash
python3 -m unittest discover -s tests
```

## 라이선스

[MIT](LICENSE). 저작권 표시만 남기면 자유롭게 쓰고, 고치고, 다시 배포할 수 있습니다.
