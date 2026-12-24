# Blender Studio MCP 0.6.0rc1 | AI 호출과 실행 구조

세 도구 `search`, `observe`, `execute`를 유지합니다. 0.5의 SDK 함수 45개와 기존 Python·화면 이동 호출은 기본 `full` 프로필에서 계속 사용할 수 있습니다. 기본 권한은 읽기 전용입니다. 기존 설정은 변경하지 않습니다.

## 모드 선택

| 설정 | 기본값 | 의미 |
|---|---|---|
| STUDIO_TRUSTED | 0 | 1로 시작해야 편집·렌더·파일 열기가 허용됩니다. 호출 인자로 바꿀 수 없습니다. |
| STUDIO_PROFILE | full | full은 범용 인터페이스, guided는 execute에 steps만 허용하는 선택형 인터페이스입니다. |
| STUDIO_TRANSPORT | direct | direct는 신뢰 모드의 현재 씬 코드 실행을 로컬 애드온으로 보냅니다. backend는 기존 서버의 stdio 경로를 사용합니다. |
| BLENDER_MCP_PORT | 9876 | 두 경로 모두 127.0.0.1의 같은 포트에 연결합니다. |

`guided`도 데이터와 시스템을 격리하는 샌드박스가 아닙니다. 다른 클라이언트 또는 애드온의 권한을 바꾸지 않습니다. 문서 조회, 파일 요약, 화면 캡처, 기존 CLI 기능에는 기존 Blender Lab 서버가 사용됩니다. 공식 서버가 별도로 설치되어 있어야 합니다. `guided`에서 일반 Python·파일 실행·화면 이동을 위한 execute는 거부됩니다. 전체 SDK나 캐릭터 편집에는 `full`을 사용하세요.

## 오브젝트와 키프레임 만들기

`execute`에는 아래처럼 `steps`만 보냅니다. 한 번에 1~64개 명령을 순서대로 실행합니다. 이름과 액션 이름은 자동 반환됩니다. 화면 이동용 `allow_edits`나 Python 결과를 담는 `result`를 인자로 넣지 마세요.

```json
{
  "steps": [
    {"op":"box","name":"Plinth","size":[1.2,0.9,0.16],"location":[0,0,0.08]},
    {"op":"bevel","name":"Plinth","width":0.03,"segments":4},
    {"op":"material","name":"Plinth","color":"#156F65","roughness":0.45},
    {"op":"sphere","name":"Pearl","radius":0.18,"location":[0,0,0.34]},
    {"op":"animate","name":"Pearl","clip":"Rise","interpolation":"LINEAR",
     "keys":[{"frame":1,"location":[0,0,0.34]},{"frame":18,"location":[0,0,0.9]}]}
  ]
}
```

`observe`에 `{"kind":"sheet","targets":["Plinth","Pearl"],"frames":[1,9,18],"views":["front"]}`를 보내 움직임을 확인할 수 있습니다. 같은 씬에서 예제를 다시 실행한다면 다른 이름을 사용하세요.

| op | name 외 필수 필드 | 선택 필드 |
|---|---|---|
| box | size | location |
| cylinder | radius, depth | location |
| sphere | radius | location |
| bevel | width | segments |
| material | color | metallic, roughness |
| animate | clip, keys | interpolation |

- 벡터는 XYZ 순서입니다. 위치는 중심이고 크기는 전체 치수입니다. 색은 #RRGGBB입니다.
- `bevel`과 `material`은 현재 묶음에서 생성한 메시만 대상으로 하며 대상별로 한 번씩 호출합니다. `animate`는 새 오브젝트나 기존 애니메이션 데이터가 없는 로컬 오브젝트를 지원합니다.
- 액션마다 프레임 번호가 증가하는 키 1~240개를 전달합니다. 키는 `frame`과 `location`, `rotation`, `scale` 중 하나 이상이 필요합니다. 회전은 오일러 라디안입니다. 기본 보간은 LINEAR이며 BEZIER와 CONSTANT도 지원합니다.
- 서버는 형식과 필드 조합을 검사합니다. 그 후 Blender가 이름 충돌, 대상 존재, 애니메이션 및 잠금 상태를 먼저 확인합니다. 실행 중 오류가 나면 이 호출에서 추적한 새 오브젝트·메시·액션·재질을 정리하고 기존 대상 자세를 되돌립니다. 작업 폴더의 파일, 다른 요청, 콜백의 부수 효과, 프로세스 종료는 복구하지 않습니다.
- 모호하거나 잘못된 요청은 오류 메시지로 반환합니다. 쓰기 응답이 끊겨도 다른 경로로 자동 재전송하지 않습니다. 응답 유실 시 현재 씬을 먼저 확인하세요.

## 실행 구조

`direct`는 승인된 로컬 애드온 프로토콜의 execute 메시지를 현재 씬에 한 번 전송합니다. 세션마다 직렬화하고, 응답 상한 16 MiB와 300초 대기 한도를 둡니다. 타임아웃이 Blender 내부 실행을 취소하는 것은 아닙니다.

SDK 코드는 Blender 프로세스 내부에서 파일별 컴파일 결과만 재사용합니다. 파일 위치·수정시각·상태변경시각·크기·inode로 갱신을 판단합니다. 요청마다 모듈 이름 공간을 만들고 호출 후 원래 상태로 정리합니다. 사용자 변수·씬 오브젝트는 캐시하지 않습니다. SDK 수정 중에는 검색 카탈로그 갱신을 위해 서버를 재시작하세요.

문서 응답은 요청 인자와 명시한 필드를 기준으로 같은 서버 세션에서만 재사용합니다. 최대 128건, 직렬화한 텍스트 2 MiB를 기준으로 오래된 항목부터 제거하며 한 건이 256 KiB를 넘으면 저장하지 않습니다. 현재 씬 정보와 이미지, 실패 결과는 캐시 대상이 아닙니다.

## 테스트

```sh
uv sync --locked
uv run --locked python -m unittest discover -s tests -v
uv run --locked python tests/integration_execution.py
STUDIO_TRANSPORT=backend uv run --locked python tests/integration_execution.py
```

통합 테스트는 Blender 5.3.1과 Blender Lab MCP 1.0.3의 애드온이 필요합니다. 별도 프로세스에서 임시 씬만 편집합니다. 비교 방법은 [벤치마크 프로토콜](../benchmarks/README.md)을 참고하세요.
