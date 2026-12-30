# Blender Studio MCP

[데모](https://hyexe.github.io/blender-studio-mcp/?lang=ko) · [1.0.1 비동기 촬영과 미리보기](docs/phase-15.md) · [영역 보정](docs/phase-14.md) · [이미지 대조 실험](benchmarks/README.md#image-transport-control)

Blender 작업을 검색하고 실행하고 확인하는 독립 로컬 MCP 서버입니다. 1.0.1은 세 도구와 19개 SDK 모듈, 72개 함수를 제공합니다. [제품 촬영 SDK](docs/phase-12.md)와 [반복 부품·촬영 자동화](docs/phase-13.md)는 1.0.1에 포함됩니다. 서버와 SDK는 [GPL-3.0-or-later](LICENSE)로 제공됩니다. Blender Foundation 및 Blender Studio와 무관한 독립 프로젝트입니다.

[RC2 중단 복구와 실행 한도](docs/phase-11.md) · [1.0 후보 사용법](docs/phase-10.md) · [English](README.md) · [기여 가이드](CONTRIBUTING.md) · [안전한 사용](SECURITY.md) · [벤치마크](benchmarks/README.md)

| 프로필 | 용도 |
|---|---|
| full | 폭넓은 문서 탐색, 구조화 명령, Python, SDK, 화면 이동 |
| guided | 사전 검사와 제한된 편집 명령 |
| production | 제작 계획, 함수 묶음 검색, SDK Python과 검증된 게임 출력 |

![RC2로 제작한 AVERA R3 필름 카메라](docs/avera.png)

*Blender 5.3.1에서 맞춤 Python 코드로 카메라를 만들고 Studio SDK로 제품 메시 559개를 검사했습니다. Cycles로 렌더링했습니다.*

## 빠른 시작

1. [Blender Lab MCP](https://www.blender.org/lab/mcp-server/)와 애드온을 별도 설치하고 빈 테스트 씬에서 로컬 브리지를 시작합니다.
2. [uv](https://docs.astral.sh/uv/)를 준비하세요. [PyPI 1.0.1](https://pypi.org/project/blender-studio-mcp-server/1.0.1/)에 연결된 저장소가 HYEXE/blender-studio-mcp인지 확인하고 사용하는 클라이언트 명령 하나만 실행하세요.

```sh
uvx blender-studio-mcp-server@1.0.1 setup --client codex
# Claude Code 사용 시
uvx blender-studio-mcp-server@1.0.1 setup --client claude
```

설치 도구가 실행 경로를 찾아 사용자 설정에 읽기 전용 `blender-studio`를 추가합니다. 미리 보려면 `--dry-run`을 붙이세요. 다른 클라이언트는 `--client json`으로 설정을 출력하세요. 자동 탐색이 실패하면 `STUDIO_BACKEND`와 `BLENDER_PATH`를 지정하세요.

3. 클라이언트를 재시작하고 “현재 장면의 오브젝트와 카메라를 정리해 줘”라고 요청하세요. 연결에 문제가 있으면 `uvx blender-studio-mcp-server@1.0.1 doctor --live`로 확인하세요.

PyPI 게시 전 또는 소스 사용 시 저장소에서 `uv sync --locked` 후 `uv run --locked blender-studio-mcp setup --local --client codex`를 실행하세요. 이 경우 가상 환경을 유지하세요.

## 실행 준비

Python 3.11 이상과 uv, 별도로 설치된 Blender MCP 1.0.3(`blmcp`)이 필요합니다. 이 프로젝트는 기존 `blender-mcp` 실행 파일을 자식 프로세스로 시작하고 표준 입출력으로 통신합니다. 기존 서버 설정이나 애드온을 편집하지 않습니다. 이미지 배치와 레이블에는 서버 환경의 Pillow를 사용합니다. Blender 쪽에 별도 라이브러리를 설치할 필요가 없습니다. 다른 동명의 Blender MCP 구현은 검증하지 않았습니다.

프로젝트 루트에서 다음을 실행합니다.

```sh
uv sync --locked
uv run --locked blender-studio-doctor
uv run --locked blender-studio-mcp
```

서버는 표준 입력에서 MCP 요청을 기다립니다. 별도 웹 포트는 열지 않습니다. 문서 검색은 Blender 앱을 열지 않아도 됩니다. 실시간 작업에는 Blender의 MCP 애드온이 같은 포트에서 실행되어야 합니다. 컴퓨터에서 이미 사용하는 Blender 프로세스에 연결할 경우 해당 씬을 공유합니다.

## 클라이언트 연결 예시

Codex에서 사용할 때는 아래 예시의 경로를 로컬 절대 경로로 바꿔 별도 이름으로 등록할 수 있습니다. 기존 `blender` 항목은 그대로 유지합니다. 이 저장소는 설정을 자동 등록하지 않습니다.

```toml
[mcp_servers.blender_studio]
command = "/absolute/path/to/uv"
args = ["run", "--directory", "/absolute/path/to/blender-studio-mcp", "--locked", "blender-studio-mcp"]
startup_timeout_sec = 30
tool_timeout_sec = 360

[mcp_servers.blender_studio.env]
STUDIO_BACKEND = "/absolute/path/to/blender-mcp"
BLENDER_MCP_PORT = "9876"
BLENDER_PATH = "/absolute/path/to/Blender"
STUDIO_TRUSTED = "0"
STUDIO_PROFILE = "full"
STUDIO_TRANSPORT = "direct"
```

- `STUDIO_BACKEND`를 생략하면 PATH의 `blender-mcp`와 `~/.local/bin/blender-mcp` 순서로 찾습니다.
- 애드온 연결은 127.0.0.1로 고정합니다. 기본 포트는 9876입니다. `BLENDER_PATH`는 파일을 별도 프로세스로 열 때 사용하는 실행 파일입니다.
- 기본값에서는 문서 검색, 연결된 씬 조회 및 화면 캡처가 가능합니다. `STUDIO_TRUSTED=1`로 시작하면 Python 실행, 화면 이동, 파일 열기 및 렌더링도 허용합니다. 요청 인자로 실행 권한을 바꿀 수 없습니다. contacts와 sheet는 Blender SDK를 실행하므로 신뢰 모드에서만 지원합니다.
- 신뢰 모드에서는 Python이 로컬 사용자 권한으로 실행됩니다. OS 격리는 제공하지 않습니다. 복구 사본은 선택 사항입니다. 검토한 코드와 신뢰하는 작업 파일만 사용하세요. 변경 전에 별도 복사본을 보관하세요. 오류나 시간 초과가 나도 이미 적용한 변경이 남을 수 있습니다. 같은 명령을 재시도하기 전에 씬을 확인하세요.
- 기존 서버의 권한은 별도로 유지됩니다. Studio의 제한은 Studio를 통해 들어온 요청에만 적용됩니다.

## SDK 명령으로 작업하기

일반 편집에는 `execute`에 `steps`만 전달합니다. 아래 예제는 오브젝트와 베벨을 한 번에 생성합니다. `STUDIO_TRUSTED=1`로 시작한 테스트 환경에서 사용하세요.

```json
{"steps":[{"op":"box","name":"Shelf","size":[1.4,0.35,0.05],"location":[0,0,1]},{"op":"bevel","name":"Shelf","width":0.01,"segments":3}]}
```

기본 `full` 프로필은 이전 SDK 및 일반 Python 호출도 지원합니다. `guided`의 execute는 14개 명령으로 구성한 steps와 선택형 preflight를 허용합니다. `direct`는 신뢰 모드에서 현재 씬 코드 요청을 애드온으로 직접 보냅니다. 기존 서버를 통한 실행은 `STUDIO_TRANSPORT=backend`를 사용하세요. [범위와 예제](docs/phase-7.md)를 참고하세요.

## 캐릭터 작업 시작하기

`search`에 `{"scope":"sdk","query":"clips"}`를 보내 동작 관련 함수를 찾습니다. `execute(action="sdk")`에서 아래 코드를 실행하면 현재 씬의 아마추어를 분석합니다. 실제 이름은 `observe`로 확인하세요.

```python
from studio import character

result = character.analyze("Armature")
```

접촉 보정은 독립된 액션 복사본에서 수행합니다. 키프레임을 수정하기 전 `clips.checkpoint`의 반환값을 보관하면 같은 세션에서 복구할 수 있습니다. [지원하는 리그와 동작 검증 범위](docs/phase-4.md)를 확인하세요.

## 3단계 빠른 시작

신뢰 모드에서 `execute`의 `action`을 `sdk`로 설정합니다. 새 씬에서 [placement.py](examples/placement.py)의 내용을 `code`로 보내면 실제로 새 블록과 공을 만들고, 공의 위치를 교정한 뒤 비교 이미지와 복구 정보를 반환합니다.

다음은 `observe`의 인자입니다. 예제를 실행한 씬에서 사용하세요.

```json
{"kind":"contacts","targets":["Clay","Jade"]}
```

```json
{"kind":"sheet","targets":["Clay","Jade"],"views":["front","top","perspective"]}
```

임의 Python 코드에는 자동 복구가 없습니다. `repair.place`는 기본적으로 후보 위치만 계산하고 원래 위치로 되돌립니다. `apply=True`일 때만 재검사를 통과한 이동을 유지합니다. 비교 전후의 수치, 이동 범위, 복구 절차는 [검증 안내서](docs/phase-3.md)를 참고하세요.

## 세 도구 사용법

아래 JSON은 클라이언트가 각 도구에 전달하는 인자입니다. 모든 도구는 지정하지 않은 필드를 거부합니다.

### search

```json
{"query":"bevel","limit":4}
```

`scope`는 기본값 `all`, `api`, `manual`, `symbol`, `sdk`를 지원합니다. 기본 검색은 영문 API, 매뉴얼, SDK의 상위 항목을 교대로 합쳐 총 `limit`개를 반환합니다. 영문 키워드나 API 이름을 사용하세요. 로컬 문서 전체를 처음 검색할 때 수 초 이상 걸릴 수 있습니다. API와 매뉴얼 결과의 `scope`와 `index`를 같은 검색어와 함께 지정하면 해당 항목을 확장합니다. `limit`은 1~20, `context`는 0~3, `index`는 0~19입니다.

```json
{"scope":"manual","query":"bevel","index":0,"context":2}
```

`symbol`은 query와 scope만 사용합니다. 클래스 멤버가 부분 일치로 나오면 상위 문서에서 정확한 이름의 정의를 다시 찾습니다.

```json
{"scope":"symbol","query":"bpy.types.Scene.frame_current"}
```

SDK는 소스에서 추출한 함수 이름, 인자, 예제, 한국어 키워드를 검색합니다. 아래 요청은 Blender를 실행하지 않아도 동작합니다.

```json
{"scope":"sdk","query":"나뭇결"}
```

### execute

`action="sdk"`를 사용하면 현재 요청 안에서 Studio SDK를 불러올 수 있습니다. `STUDIO_TRUSTED=1`이 필요합니다. 아래 요청은 현재 씬에 상판을 추가하고 원목 재질과 베벨을 적용한 다음 이미지와 오브젝트 이름을 반환합니다.

```json
{"action":"sdk","code":"from studio import modeling, materials, rendering\ntop = modeling.box('Desk.Top', (1.6, 0.8, 0.06), (0, 0, 0.75))\nmodeling.bevel(top, width=0.015, segments=4)\nmaterials.wood(top)\nresult = rendering.preview(top)"}
```


기본 `action`은 `python`입니다. 여러 작업을 한 번에 실행하고 JSON으로 표현할 수 있는 딕셔너리를 `result`에 할당합니다. 아래 예시는 선택한 오브젝트의 이름만 읽습니다.

```json
{"code":"import bpy\nresult = {'selected': [o.name for o in bpy.context.selected_objects]}"}
```

`blend_file`에 존재하는 .blend 파일의 절대 경로를 지정하면 기존 서버의 CLI 기능을 사용합니다. 같은 파일이 연결된 Blender에서 편집 중이면 기존 서버가 임시 복사본에 미저장 변경을 동기화할 수 있습니다. CLI 변경은 명시적으로 저장하지 않으면 프로세스가 끝날 때 사라집니다.

화면 이동은 `action`을 `workspace`, `space`, `focus`, `focus_data`로 바꾸고 `target`을 지정합니다. `workspace` 외의 이동에서만 `allow_edits`를 지원합니다. 기본값은 false입니다. 이동 자체가 선택 상태, 활성 오브젝트, 작업 모드 등을 바꿀 수 있습니다.

```json
{"action":"focus","target":"Cube"}
```

### observe

빈 인자 `{}`는 씬 계층을 반환합니다. `kind`로 관찰 대상을 선택합니다.

| kind | 반환 결과와 옵션 |
|---|---|
| contacts | targets에 지정한 메시의 바닥 간격과 쌍별 관통 상태 |
| sheet | targets의 다각도 또는 프레임별 미리보기. views와 frames 선택 가능 |
| scene, object | 현재 씬의 컬렉션 계층 또는 target으로 지정한 오브젝트 정보 |
| datablocks, missing_files, libraries, paths, usage | 데이터 블록, 누락 파일, 연결 라이브러리, 경로, 파일 용도 추정. 이 다섯 종류만 blend_file도 지원 |
| layout | 현재 Blender 창의 구성과 선택 상태 |
| window, area | 창 또는 특정 영역의 PNG. area의 target 기본값은 VIEW_3D. max_bytes는 16,384~780,000의 크기 목표값 |
| thumbnail, render | 카메라를 사용한 저해상도 또는 현재 설정 렌더. 기존 서버의 임시 경로와 750,000바이트 이하 PNG/JPEG 이미지를 반환 |

```json
{"kind":"object","target":"Cube"}
```

```json
{"kind":"thumbnail"}
```

창 관련 관찰과 화면 이동에는 GUI가 필요합니다. 렌더 출력은 Blender 임시 디렉터리에 저장되며 장기 보관용 경로가 아닙니다. PNG 또는 JPEG 출력을 권장합니다. 단일 Studio 프로세스 내 요청은 순서대로 처리합니다. 다른 클라이언트와 동시 편집할 경우 동기화하지 않습니다.

## 검증

```sh
uv run --locked ruff check .
uv run --locked ruff format --check .
uv run --locked python -m unittest discover -s tests -v
```

통합 테스트는 기존 애드온이 활성화된 Blender가 필요합니다. 각 명령은 별도 프로세스와 임시 파일 및 동적 루프백 포트를 사용합니다. 테스트는 현재 작업 중인 Blender 포트를 사용하지 않습니다. GUI 테스트는 새 창을 열고 종료합니다.

```sh
export BLENDER_PATH="/absolute/path/to/Blender"
uv run --locked python tests/integration.py
uv run --locked python tests/integration_sdk.py
uv run --locked python tests/integration_sdk.py --gui
uv run --locked python tests/integration_quality.py
uv run --locked python tests/integration_quality.py --gui
```

[1단계 기능 대응표와 실측 결과](docs/phase-1.md)


## 이전 기능

[소품 인계](docs/phase-9.md) · [캐릭터 조립](docs/phase-8.md) · [리깅 및 사전 검사](docs/phase-7.md) · [실행 구조](docs/phase-6.md) · [캐릭터 SDK](docs/phase-4.md) · [시각 검증](docs/phase-3.md) · [기본 SDK](docs/phase-2.md)
