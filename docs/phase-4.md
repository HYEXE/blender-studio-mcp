# Blender Studio MCP 0.4.0 | 캐릭터 모션과 게임 에셋

`search`, `execute`, `observe` 세 도구를 유지하고 SDK를 14개 모듈, 45개 공개 함수로 확장했습니다. 새 모듈은 Blender 5.3.1 환경에서 검증했습니다. SDK 실행에는 신뢰 모드가 필요합니다. 애드온과 원본 게임 프로젝트는 수정하지 않습니다.

## 실제 캐릭터로 재현하기

[인사 동작 전송 예제](../examples/character_motion.py)는 별도로 제공해야 하는 살구 고양이와 크림 토끼를 사용합니다. 원본 GLB와 파생 캐릭터 파일은 소스 및 Wheel에 포함하지 않습니다. 새 테스트 씬에서 예제 앞에 `cat_path`와 `rabbit_path`를 절대 경로 문자열로 지정한 다음 전체를 `execute(action="sdk")`의 `code`로 보냅니다. 이 예제는 두 캐릭터를 같은 원점에 불러옵니다. 관찰할 때는 한 캐릭터의 메시만 선택하거나 리그와 소품의 위치를 함께 옮기세요.

```python
from studio import character, clips

source = "Armature"
target = "Armature.001"
pairs = character.mapping(source, target)
result = clips.retarget(source, target, range(43), bones=pairs["bones"], name="Wave")
```

이 코드는 소스의 현재 활성 액션을 사용합니다. 원하는 액션이 활성화되어 있는지 `character.analyze(source)`로 먼저 확인하세요. 실제 인사 예제는 가져온 NLA 트랙에서 `wave`를 활성화합니다. 한 요청에서 만든 변수는 다음 요청으로 이어지지 않으며 Blender 데이터는 씬에 남습니다.

## 함수와 지원 범위

| 모듈 | 함수 | 동작 |
|---|---|---|
| character | analyze | 본 부모 관계·휴식 자세·크기·방향 추정, 연결 메시와 활성 액션 및 트랙 조회 |
| character | mapping | 정확한 이름을 우선하고 접두사와 일부 휴머노이드 별칭을 처리. 모호한 별칭은 제외 |
| character | weights | 빈 가중치, 합계와 영향 본 개수 검사. `fix=True`는 복제본에만 적용 |
| clips | checkpoint, restore | 활성 액션 백업, 같은 Blender 세션과 리그에서 백업을 복제해 활성화 |
| clips | retarget | 대응 본의 휴식 축에 맞춰 로컬 쿼터니언과 위치·스케일 키를 새 액션에 기록 |
| clips | foot_lock | 접지 구간에서 발목 본 시작점을 월드 좌표에 고정 |
| clips | hand_contact | 손목 본 시작점이 소품의 로컬 접점 또는 처음에 가장 가까웠던 표면 지점을 따라가도록 보정 |
| clips | evaluate | 월드 좌표의 기준점 오차, 수평 이동, 높이 범위, 최대 샘플 속도와 허용치 초과 프레임 측정 |
| game | lod | 원본을 유지하고 바인드 상태에서 삼각형 수를 줄인 사본 생성 |
| game | bake_color | 활성 UV와 Cycles의 Diffuse Color 패스를 사용해 새 베이스 컬러 PNG 생성 |
| game | export_asset | 선택한 리그와 메시를 현재 씬 구간에 맞춰 로컬 GLB 또는 FBX로 저장 |

### 리타게팅과 접촉 보정

상체와 좌우 허벅지의 휴식 위치로 방향을 추정하고 입·눈·코가 있으면 정면 부호를 보정합니다. 방향은 휴리스틱입니다. 대응 이름을 항상 검토하세요. 자동 매핑으로 맞지 않는 경우 `bones={"SourceBone":"TargetBone"}`처럼 명시합니다. 본 이름 25개를 두 모델에서 공통으로 찾았고 고양이 꼬리의 `tailBend`와 `tailTip`은 토끼에 대응 본이 없어 제외했습니다.

`retarget`은 호환되는 부모 계층, 같은 캐릭터 전방축을 가진 FK 리그용입니다. 기본 위치 배율은 대응 본의 로컬 Z 높이 비율입니다. `scale`로 지정할 수 있습니다. 오브젝트 레벨의 이동은 복사하지 않습니다. 매핑에서 제외된 대상 본은 휴식 자세를 사용합니다. 원본의 하체 길이와 대상의 체형이 크게 다르면 추가 IK 보정이 필요합니다. 활성 NLA 레이어 혼합, 드라이버, 제약이 있는 컨트롤 리그, 잠긴 회전 및 오일러 본은 지원 범위를 벗어납니다. 작업용 액션은 단일 슬롯·단일 레이어를 사용합니다.

```python
from studio import clips

saved = clips.checkpoint("Armature.001")
try:
    fix = clips.foot_lock(
        "Armature.001",
        ["thighR", "shinR", "shoeR"],
        range(7, 17),
        anchor=(0.122, -0.387, 0.068),
        pole=(0.2, -1.4, 0.15),
    )
    result = {"fix": fix, "checkpoint": saved}
except Exception:
    clips.restore(saved)
    raise
```

위 수치는 검증용 걷기 경로에 맞춘 예시입니다. 다른 장면에서는 실제 접지 구간을 지정하고, 필요하면 `anchor`를 생략하여 첫 프레임의 발목 위치를 사용하세요. `pole`은 무릎이나 팔꿈치를 굽힐 쪽의 월드 좌표입니다. 세 본은 부모에서 자식 순으로 연결되어야 합니다. 다리나 팔의 길이를 늘리지 않고 두 관절의 회전을 풀고 끝 본의 방향을 유지합니다. 접촉 구간은 활성 액션 범위 안의 연속된 정수 2~1,000프레임입니다.

교정은 액션 사본에서 수행합니다. 인접한 샘플 자세를 보존하기 위해 가능한 경우 구간 전후 한 프레임에 보호 키를 기록합니다. 모든 지정 프레임의 오차를 검사하고 도달할 수 없거나 허용치가 초과되면 기존 액션으로 돌아갑니다. 희소 키의 서브프레임 보간이 달라질 수 있습니다. 백업을 복구할 때는 `clips.restore(saved)`를 사용하세요. 백업은 애니메이션 액션에 한정됩니다. 오브젝트 추가, 재질 편집, 제약이나 파일 전체의 변경을 취소하지 않습니다.

손목의 접촉 목표는 `grip`으로 소품 로컬 좌표를 지정합니다. 생략하면 첫 샘플에서 가까운 표면점을 사용합니다. 소품이 강체처럼 이동하는 경우에 적합합니다. 손가락 개별 자세, 발바닥의 접촉 면적이나 신체 관통 여부까지 이 오차로 판단할 수는 없습니다.

### 게임용 파일

```python
from studio import character, game

rig = "Armature.001"
body = "body-rabbit"
result = {
    "audit": character.weights(body),
    "lod": game.lod(body, ratios=(0.5, 0.25)),
    "texture": game.bake_color(body, "/tmp/rabbit-color.png", size=512),
    "asset": game.export_asset([rig, body], "/tmp/rabbit.glb", preset="three"),
}
```

- 가중치 보정은 영향도가 큰 본부터 기본 4개를 남기고 합을 1로 맞춥니다. 무가중치 버텍스는 휴식 자세에서 가까운 변형 본에 연결합니다. 자동으로 해결하기 어려운 의상과 관절 주변은 직접 확인하세요.
- LOD는 아마추어 이외의 모디파이어나 셰이프 키가 없는 메시에서 생성합니다. 사본이 원본과 같은 위치에 생기므로 필요 없는 단계는 숨기세요. UV 레이어 수와 가중치를 확인합니다.
- 베이킹은 기존 UV를 사용합니다. 자동 UV 생성, PBR 전체 채널 변환, 베이크 결과의 자동 재할당은 포함하지 않습니다.
- `three`는 Y-up GLB, `unity`는 -Z 전방·Y-up FBX, `unreal`은 -Y 전방·Z-up FBX로 출력합니다. 두 FBX 설정은 단위 적용 방식도 다릅니다. 원본과 별도 경로가 필요하며 기존 파일은 덮어쓰지 않습니다. 내보내기 전에 씬의 프레임 구간과 활성 액션을 확인하세요. 엔진 내부 임포터에서의 축·크기·재질 재현은 별도 확인이 필요합니다.

## 재현 명령

[통합 테스트](../tests/integration_character.py)는 원본을 읽어 별도 Blender 프로세스와 임시 씬에서 실행합니다. 두 GLB의 리그, 트랙, 버텍스 수와 대응 본 이름에 맞춘 회귀 테스트입니다. 환경 변수로 경로를 지정합니다.

```sh
export BLENDER_PATH="/absolute/path/to/Blender"
export STUDIO_CAT_GLB="/absolute/path/to/apricot-cat-motion.glb"
export STUDIO_RABBIT_GLB="/absolute/path/to/cream-rabbit-motion.glb"
uv run --locked python tests/integration_character.py
uv run --locked python tests/integration_character.py --gui
```

결과물을 보관하려면 `STUDIO_TEST_PREVIEW`를 비어 있는 별도 폴더로 지정합니다. 기존 내보내기 파일과 이름이 겹치면 거부합니다. GUI 테스트는 현재 작업 창과 분리해 실행됩니다.

## 검증 기록

macOS, Blender 5.3.1, blender-mcp 1.0.3, Python 3.13.5, MCP SDK 1.30.0에서 테스트했습니다.

- 걷기 25프레임, 인사 43프레임, 앉기 20프레임을 전송했습니다. 앉기는 골반 궤적과 렌더를 확인했으며 특정 의자의 좌면 접촉까지 검증하지 않았습니다.
- 제자리 걷기에 프레임당 Y -0.03의 이동을 추가했습니다. 7~16프레임 발목의 첫 위치 대비 최대 수평 이동이 0.032529에서 0.000001 미만으로 줄었습니다. 구간 밖 0·6·17·24프레임의 위치를 대조했습니다.
- 인사 43프레임에서 왼손목의 지정 손잡이 지점에 대한 최대 거리가 0.180969에서 0.000001 미만으로 줄었습니다. 오른손의 인사는 유지됐습니다.
- 도달 불가능한 목표를 거부하고 활성 액션·프레임을 확인했습니다. 복구한 키 좌표, 양쪽 핸들, 보간 방식이 백업과 일치했습니다.
- 13,109개 버텍스 중 테스트 사본에 인위적으로 만든 오류 2건을 검출했습니다. 보정 사본에서 오류 0건, 손상된 사본에서 2건, 원본에서 0건을 다시 확인했습니다.
- 원본과 두 LOD의 삼각형 수는 24,892 / 12,446 / 6,222개입니다. 512×512 컬러 PNG를 베이크했습니다.
- GLB는 0~42, FBX는 1~43프레임으로 다시 열렸습니다. 시작 프레임을 맞추고 5개 시점의 양쪽 손목 좌표를 비교했습니다. 최대 오차는 세 형식 모두 0.000001 미만이었으며 아마추어, 스킨 메시, 이미지 텍스처와 버텍스 변형도 확인했습니다.
- 외부 도구 3개의 직렬화 크기는 3,847바이트로 0.3.0과 같습니다. 모델 토큰 사용량이나 비용은 측정하지 않았습니다.
