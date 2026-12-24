# Blender Studio SDK 0.2.0

## 시작하기

`search`에 `{"scope":"sdk","query":"modeling"}`을 보내면 모델링 함수의 인자, 설명, 한 줄 예제가 반환됩니다. 개별 함수는 `modeling.box` 또는 `studio.modeling.box`로 검색합니다. 한국어는 설명에 포함된 키워드를 지원합니다. `limit`은 최대 20입니다.

`execute`에서 `action`을 `sdk`로 설정하고 다음 코드를 `code` 문자열에 넣습니다. 기존 `python` 모드는 그대로 동작합니다. 로컬 Blender의 오브젝트 모드에서 신뢰한 코드만 실행하세요. Blender 안에 별도 패키지를 설치할 필요가 없습니다.

```python
from studio import modeling, materials, scene, rendering, validation

top = modeling.box("Oak.Top", size=(1.6, 0.8, 0.06), location=(0, 0, 0.75))
modeling.bevel(top, width=0.015, segments=4)
materials.wood(top, color="#A87548")
parts = [top]
for x in (-0.7, 0.7):
    for y in (-0.3, 0.3):
        leg = modeling.cylinder("Oak.Leg", 0.035, 0.72, (x, y, 0.36))
        materials.pbr(leg, "#234841")
        parts.append(leg)
scene.organize(parts, "Furniture", move=True)
result = rendering.preview(parts)
result["geometry"] = validation.mesh(parts)
```

이미지는 MCP 이미지 블록으로 한 번만 전달됩니다. `structuredContent.result`에는 오브젝트 이름, 해상도와 추가한 검사 결과가 남습니다. 다음 요청에서는 Python 변수를 재사용할 수 없습니다. Blender에 남은 실제 이름을 `observe`의 `{"kind":"object","target":"Oak.Top"}`처럼 지정하거나 `scene.get`으로 가져옵니다. 같은 이름이 있으면 Blender가 숫자를 덧붙일 수 있습니다.

## 함수 목록

| 모듈 | 함수 | 주요 동작 |
|---|---|---|
| scene | get, select, transform, duplicate, organize | 현재 씬 조회, 선택, 로컬 변환, 복제, 컬렉션 연결 및 이동 |
| modeling | box, cylinder, sphere, bevel, boolean, apply | UV가 있는 메시 생성, 이름별 모디파이어 설정 및 적용 |
| materials | assign, pbr, wood, texture | 재질 슬롯 할당, Principled BSDF, 절차적 원목, UV 이미지 |
| rendering | camera, area_light, preview | 카메라와 조명 배치, 선택한 메시만 임시 씬에서 Cycles 렌더 |
| validation | mesh | 삼각형, 경계, 비다양체 에지, 고립 요소, 면 방향 불일치, 면적, 크기 |
| export | save, load | GLB와 FBX 쓰기 및 읽기 |
| animation | action, keyframe | 새 액션과 위치·회전·크기 키프레임, 보간 |
| rigging | chain, ik, bind | 연결된 본 생성, IK와 폴 타깃, 명시적인 버텍스 가중치 바인딩 |

## 사용 시 유의할 점

- 숫자는 Blender 단위를 사용하며 회전은 라디안입니다. 모델링 함수는 실제 Blender 오브젝트를 반환합니다. JSON 결과에는 `o.name`처럼 직렬화 가능한 값만 담으세요. `scene.organize`는 기본적으로 컬렉션 연결만 추가합니다. `move=True`는 기존 연결을 옮깁니다.
- 베벨과 불리언은 같은 이름을 다시 지정하면 기존 설정을 갱신합니다. 불리언 피연산자는 남습니다. `apply`는 원본 메시를 변경하므로 단일 사용자 메시에서만 허용합니다. 연결 복제된 메시의 재질을 변경하면 해당 메시 데이터를 복사합니다.
- `rendering.preview`는 현재 프레임의 메시를 복사하고 원래 씬의 카메라와 조명을 유지합니다. CPU Cycles, 64~1024픽셀, 1~64샘플을 지원합니다. 750,000바이트를 초과하면 해상도를 낮춰야 합니다. Blender의 Render Result는 교체될 수 있습니다. 전체 씬 카메라 렌더는 기존 `observe(kind="render")`를 사용합니다.
- `validation.mesh`는 기본적으로 모디파이어를 계산한 메시를 검사합니다. 경계 에지도 비다양체 수에 포함됩니다. 열린 표면에서 경계가 곧 결함을 뜻하지는 않습니다. 교차나 애니메이션 품질을 자동 판정하지 않습니다.
- `export.save(parts, "/absolute/path/desk.glb")`는 기존 폴더 안의 새 파일에만 씁니다. 임시 파일과 최종 파일이 같은 파일시스템에서 하드 링크를 지원해야 합니다. `export.load(path)`는 현재 씬에 오브젝트를 추가합니다. 절차적 재질은 별도 베이킹을 제공하지 않으므로 내보낸 파일의 외형이 달라질 수 있습니다. 애니메이션 내보내기 옵션은 기본적으로 꺼져 있습니다.
- `animation.keyframe`은 일반적인 오브젝트의 XYZ 변환 키를 지원합니다. `rigging.bind`에 본 이름별로 버텍스 순서에 맞는 가중치 목록을 전달합니다. 각 버텍스에서 합은 1이어야 합니다. 자동 웨이트 생성은 지원하지 않습니다. 직선에 가까운 체인은 `rigging.ik(..., pole=guide)`로 굽힘 방향을 지정하세요.
- SDK는 신뢰 모드의 일반 Python과 같은 권한으로 작동합니다. 서버와 Blender가 로컬 SDK 패키지 경로를 공유해야 합니다. 이미 `studio`라는 모듈이 Blender에 로드되어 있다면 이름 충돌을 방지하기 위해 실행을 거부합니다. 각 호출 후 임시 모듈 등록은 해제되며 모델 변경은 남습니다. 실행 실패 시 자동 롤백은 없습니다.

## 실측 기록

macOS, Blender 5.3.1, blender-mcp 1.0.3, Python 3.13.5, Python MCP SDK 1.30.0에서 확인했습니다. 1단계와 동일한 방식으로 측정한 신뢰 모드 도구 정의 크기는 3,123바이트입니다. 기존 서버 18,911바이트 대비 약 83.5% 감소했습니다. 실제 비용이나 토큰 수를 측정한 값은 아닙니다.

- [책상 예제](../examples/desk.py)를 별도 테스트 씬에서 실행하고 [Cycles PNG](desk.png)와 [GUI 캡처](desk-viewport.png)를 확인했습니다. 미리보기 전후 오브젝트, 씬, 카메라, 메시, 조명, 월드 개수와 활성 오브젝트를 검사했습니다.
- GLB와 FBX 재입력 결과 모두 메시 32개, 삼각형 18,836개로 일치했습니다. 상판의 크기는 두 형식 모두 1.72 × 0.79 × 0.068이었습니다. 기존 파일 덮어쓰기 거부와 선택 상태 복원도 검사했습니다.
- 위치 키를 프레임 1과 21에 각각 X=0, X=4로 설정했습니다. 선형 보간으로 6프레임에서 X=1을 확인했습니다. 본 두 개와 폴 타깃을 사용한 테스트에서 IK 끝점 오차는 약 0.00018이었습니다. 본에 100% 연결한 메시의 버텍스는 본을 따라 Z 방향으로 1만큼 이동했습니다.
- SDK 검색과 권한, 예제 구문, 모듈 정리, 잘못된 입력, 원본 도구와의 호환성을 테스트했습니다. 검증 범위는 이 Mac의 일반 정적 메시, 단순 액션과 본 체인입니다. 다른 운영체제, 복잡한 NLA·리깅, 외부 엔진의 재질 호환성은 미검증입니다.
