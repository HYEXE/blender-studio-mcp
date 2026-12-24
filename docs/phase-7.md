# 7단계 · Guided로 검증하며 편집하기

기존 `search`, `execute`, `observe` 세 도구를 유지합니다. 0.7.0rc1은 [6단계](phase-6.md)의 여섯 명령에 여덟 개를 추가합니다. 기본 프로필은 full, 기본 권한은 읽기 전용입니다. 별도 모델 설치 없이 Codex가 도구를 호출할 수 있습니다. 편집에는 신뢰하는 로컬 환경에서 서버를 시작할 때 `STUDIO_TRUSTED=1`이 필요합니다.

## 연결된 관절을 만들고 확인하기

1. `observe`에 `{"kind":"scene"}`을 보내 현재 씬을 확인합니다.
2. 다음 인자로 `execute`를 호출합니다. `preflight`는 형식과 크기 제한, 대상 이름, 본 순서 및 의존성 등을 검사합니다. 실제 오브젝트는 생성하지 않습니다.

```json
{
  "preflight": true,
  "steps": [
    {"op":"chain","name":"Arm","points":[[0,0,0],[0.2,0,0.7],[0,0,1.4]]},
    {"op":"sphere","name":"Handle","location":[0.8,0,0.7],"radius":0.08},
    {"op":"ik","name":"Arm","bone":"Bone_2","target":"Handle","chain_length":2}
  ]
}
```

3. 결과에 `preflight: true`가 있고 생성 예정 이름이 맞으면 `preflight`를 빼고 한 번만 실행합니다. 서버가 조건을 다시 검사합니다. 사전 검사는 자원을 예약하거나 IK 도달성, 실제 충돌 해소 가능성을 보장하지 않습니다.
4. `observe`에 `{"kind":"rig","target":"Arm"}`을 보내 본 계층·바인딩 메시·액션을 확인합니다. 이 조회에는 신뢰 모드가 필요합니다. 움직임은 메시가 있어야 렌더에서 확인할 수 있습니다. 전체 동작 예제는 [통합 테스트의 DEMO](../tests/integration_guided.py)를 참고하세요.

## 추가 명령

모든 명령에 op와 name을 넣습니다. 기존 오브젝트를 임의로 변경하지 않도록 아래 명령의 편집 대상을 같은 호출에서 만든 오브젝트로 제한합니다.

| op | name | 필수 인자 | 선택 인자와 동작 |
|---|---|---|---|
| transform | 새 메시 | location, rotation, scale 중 하나 이상 | 회전은 라디안, 애니메이션보다 먼저 적용 |
| wood | 새 메시 | 없음 | color, roughness, axis. material과 중복 금지 |
| camera | 새 카메라 | location, look_at | lens 기본 50 mm. 활성 카메라 유지 |
| area_light | 새 조명 | location, look_at | power 기본 300, diameter 기본 2 |
| chain | 새 아마추어 | points | XYZ 점 2~65개를 연결해 Bone_1부터 생성 |
| ik | 새 체인 | bone, target | chain_length 기본 2. 목표는 바인딩하지 않은 새 메시 |
| bind | 새 메시 | armature, bone | 모든 정점을 지정한 본에 가중치 1로 연결 |
| place | 새 정적 메시 | max_move | floor 기본 0, obstacles에 장애물 메시 이름 지정 |

place는 명시된 장애물과 바닥만 검사합니다. 평가된 닫힌 메시에서 최대 12번 후보를 검사하고, 성공 시 변경 전후 문제 수와 이동량을 반환합니다. 허용 거리를 넘거나 검증에 실패하면 실패로 처리하고 추적 중인 새 데이터와 기존 애니메이션 대상의 자세를 정리합니다. 오류가 발생한 모든 외부 콜백이나 Blender 강제 종료까지 되돌릴 수는 없습니다. 기존 리그 수정, 정점별 혼합 가중치와 파일 출력은 계속 full의 SDK를 사용합니다.

## 클라이언트에서 수정 기회를 한 번 주기

[workflow.run_guided](../src/blender_studio_mcp/workflow.py)는 MCP 세션과 후보 인자를 받는 선택형 Python 클라이언트 함수입니다. 서버는 모델을 별도로 호출하지 않습니다.

```python
from blender_studio_mcp.workflow import run_guided

report = await run_guided(client, proposal, revise=revise, verify=verify)
```

- proposal은 `{"steps":[...]}`입니다. 코드 형식이 들어오거나 사전 검사가 거절되면 현재 씬을 조회하고 호출자가 제공한 비동기 함수 `revise(problem, scene)`에 한 번만 새 계획을 요청합니다. 원래 Python은 실행하지 않습니다. 수정 함수가 없거나 재검사도 실패하면 rejected를 반환합니다.
- 실제 쓰기는 최대 한 번입니다. 전송 오류나 응답 유실 시 자동 재전송을 하지 않습니다. 예외를 받은 클라이언트는 씬을 확인해야 합니다.
- 생성된 이름·액션 목록과 실제 대상 이름, 체인 본 개수, 기본 바닥의 접촉을 확인합니다. 별도 높이의 바닥은 place 내부 검사에서 처리합니다. `verify(result, observations)`로 추가 기준을 지정할 수 있습니다. 검증 불일치 시 needs_review를 반환하며 이미 실행한 편집을 다시 쓰지 않습니다. verified의 의미는 해당 검사 통과로 한정됩니다.

## 문서 검색과 실행

큰 클래스 문서에서 멤버가 누락되면, 설치 경로가 명확한 Blender Lab 1.0.3 가상환경의 해당 RST에서 정확한 선언을 읽습니다. 파일이 없거나 형식이 다르면 기존 검색을 사용합니다. 직접 읽은 본문은 원래 RST 들여쓰기와 타입 표기를 유지할 수 있습니다. 검색 문서는 세션에서만 캐시합니다. 같은 Blender에 0.6과 0.7이 번갈아 연결할 때는 각각 별도 컴파일 캐시를 사용합니다.

```sh
uv run --locked python -m unittest discover -s tests
uv run --locked python tests/integration_guided.py
STUDIO_TRANSPORT=backend uv run --locked python tests/integration_guided.py
```

[벤치마크 재현 방법](../benchmarks/README.md)과 [배포 절차](release.md)을 함께 확인하세요.
