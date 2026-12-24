# 8단계 · 조립형 캐릭터 제작

0.8.0rc1은 기존 full과 guided를 유지하고, 신뢰하는 로컬 제작 환경용 production 프로필을 추가한다. 기본은 여전히 읽기 전용 full이다. 별도 모델 서버나 API 키는 필요하지 않다.

## 도구와 권한

서버 시작 시 `STUDIO_PROFILE=production`을 지정한다. `STUDIO_TASK`는 asset(기본), model, motion, export 중 하나다. 작업에 따라 서버가 안내하는 SDK 항목이 바뀌고 세부 사용법은 요청한 시점에 search로 조회한다. 작업 선택은 권한 경계가 아니다. 변경하려면 세션을 다시 시작한다.

- `search({"query":"assembly.shell"})`은 SDK 서명과 예제를 최대 세 건 반환한다.
- `observe({})` 또는 `observe({"target":"Pip"})`은 씬이나 오브젝트 요약을 반환한다.
- `execute({"code":"result={'count':len(studio.character.analyze('Pilot')['bones'])}"})`는 서버 시작 시 STUDIO_TRUSTED=1인 경우에만 허용된다. 일반 Python을 로컬 사용자 권한으로 실행하므로 코드를 검토하고 별도 작업 씬을 사용한다. 구조화 명령만 허용하려면 guided를 사용한다.

## 모델링과 리깅

각 부품은 본 또는 가중치 사전, 재질 키, 중심, 전체 치수, 모서리 값, 축을 가진다. 양수는 둥근 상자의 베벨 폭, 0은 타원체, 음수는 원기둥이다. X·Y는 Z 방향으로 만든 부품을 회전한다. 팔레트 값 순서는 sRGB 색, 거칠기, 금속성, 발광 강도다. 가중치는 정점당 최대 4개, 합 1이다. 한 부품의 모든 정점에 같은 가중치를 적용한다. 정점별로 다른 가중치를 직접 지정할 때는 rigging.bind를 사용한다.

```python
from studio import assembly

body = assembly.shell(
    "Body",
    [("Root", "Sea", (0, 0, 0.5), (0.6, 0.5, 1), 0.08, "Z")],
    {"Sea": ("#117579", 0.35, 0.15, 0)},
)
rig = assembly.skeleton("Actor", body, [("Root", (0, 0, 0), (0, 0, 1), None)])
clip = assembly.bake(rig, "Turn", [(1, (0, 0, 0), {}), (25, (0, 0, 0), {"Root": (0, 0, 1.2)})])
result = {"mesh": body.name, "rig": rig.name, "action": clip.name}
```

skeleton은 원점에서 변환이 적용된 수정 가능한 메시와 부모가 앞에 오는 본 목록을 받는다. bake는 표준 상속 설정의 제약 없는 쿼터니언 리그에서 프레임, 루트 변위, 아마추어 공간의 레스트 자세 기준 XYZ 회전(라디안)을 받는다. 생략한 본의 회전은 0이다. 한 액션에서 프레임은 엄격히 증가해야 한다.

sequence는 단일 루트와 모든 본의 쿼터니언, 루트 위치에만 키가 있는 액션을 연결한다. 수평 이동을 누적하고 전환 프레임에서 회전을 구면 보간한다. 전환 중 발 고정은 보장하지 않으므로 접촉이 중요하면 별도로 검사한다. deliver는 본체와 리그만 선택해 새 폴더에 액션별 GLB와 Unity 축 설정의 FBX를 만든다. 실패하면 이미 저장된 파일이 남을 수 있다. 다른 폴더로 재개한다.

## 저장 및 재개

`assembly.checkpoint`는 기존 파일을 덮어쓰지 않고 새 절대 경로로 사본을 저장한다. 외부 상대 경로는 재배치하지 않으므로 독립적으로 열 수 있는 씬을 권장한다. `blender_studio_mcp.production.produce`는 호출자가 지정한 순서대로 단계별 코드를 한 번 실행하고, 판정 함수가 허용한 결과와 체크포인트 파일의 SHA-256, 앞 단계까지의 코드 식별자를 기록한다. [실제 예제](../benchmarks/eight.py)의 execute 어댑터는 MCP 반환값에서 result를 추출한다.

```python
from blender_studio_mcp.production import produce

results = await produce(execute, stages, folder, verify=valid)
```

재개 시 마지막 정상 단계의 blend를 별도 Blender에서 열고 같은 작업 폴더와 계획에 `resume="rig"`처럼 단계명을 지정한다. 변경된 선행 코드, 다른 파일, 수정된 씬, 같은 이름의 후속 파일은 거절한다. 재개할 때 실패한 외부 출력의 잔존 여부를 확인한다. 자동으로 현재 씬을 닫거나 실패한 쓰기를 반복하지 않는다. 이미 성공한 단계까지 다시 만들려면 새 폴더와 새 씬을 사용한다.

## 로봇 샘플

[부품 설계](../benchmarks/robot/design.py), [동작 생성](../benchmarks/robot/poses.py), [세 구성의 요청](../benchmarks/robot/plans.py), [독립 판정](../benchmarks/robot/judge.py), [재현 절차](../benchmarks/README.md)를 참고한다. Walk는 24fps로 한 보행 주기에 -Y 방향으로 0.88 이동한다. 게임에서 루트 이동을 적용할 때 캐릭터 컨트롤러에서 같은 거리를 중복 적용하지 않는다.
