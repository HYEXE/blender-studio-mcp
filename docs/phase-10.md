# 1.0.0rc1 · 제작 계획부터 내보내기까지

기존의 search, execute, observe를 유지한다. 기본 프로필은 full이며 쓰기는 비활성화되어 있다. 새 기능은 별도 Blender 씬에서 검증한다.

## 설치와 진단

Python 3.11 이상, 별도로 설치한 Blender Lab MCP 1.0.3과 Blender 5.3.1에서 테스트한다. 소스 디렉터리에서 다음 명령을 실행한다.

```sh
uv sync --locked
export BLENDER_PATH="/absolute/path/to/Blender"
export STUDIO_BACKEND="/absolute/path/to/blender-mcp"
uv run --locked blender-studio-doctor
uv run --locked blender-studio-doctor --live
```

첫 검사는 실행 파일 탐색, SDK 읽기, 작업 설정과 독립 검사 파일의 존재를 확인한다. 두 번째는 공식 서버를 통해 현재 씬의 메타데이터를 읽는다. live 검사가 실패하면 Blender에서 애드온이 켜졌는지와 BLENDER_MCP_PORT가 일치하는지 확인한다. 직접 연결 경로의 편집 권한은 별도로 시험한다.

기본 설정은 [루트 안내서](../README.md)를 따른다. 새 도구 안내를 보려면 클라이언트의 서버 환경에 STUDIO_PROFILE=production과 STUDIO_TASK=interaction을 설정한다. 프로필 변경 후 서버를 다시 시작한다. STUDIO_TRUSTED=1은 임의의 로컬 Python 실행을 허용하므로 검토한 코드와 독립 씬에서만 사용한다.

## 제작 요청과 검색

1. observe에 빈 객체를 전달해 현재 씬을 확인한다. 특정 대상은 target에 이름을 넣는다.
2. search에 아래 예제처럼 하나의 요청을 보낸다. plan은 작업 프로필의 단계와 관련 SDK 서명을 묶는다. 한국어·영어 키워드는 규칙으로 분류한다. 별도 모델을 구동하지 않는다.
3. 함수 이름을 쉼표로 구분하면 한 번에 12개까지 예제와 인자 설명을 확인할 수 있다. 기존 단일 함수 이름 검색도 지원한다.

```json
{"query":"두 캐릭터가 물건을 건네는 애니메이션을 만들고 카메라를 확인해 GLB로 저장"}
```

```json
{"query":"interaction.handoff, interaction.audit, delivery.visibility, delivery.bundle"}
```

## 검증과 내보내기

이 예제는 활성 카메라, 애니메이션과 소품 위치 표식이 이미 있는 테스트 씬에서 사용한다. 각 블록은 Production의 execute에 code로 보내며, 한 번에 하나의 결과 사전을 반환한다. 호출 간 변수는 공유되지 않는다.

```python
result = studio.delivery.visibility(["Actor", "Prop"], [1, 12, 24], margin=0.03)
```

프레임별로 메시 경계 상자를 카메라에 투영하고, 중심까지의 첫 교차 물체를 검사한다. Empty는 원점을 사용한다. 최대 4,096개 대상·프레임 조합을 확인하고 처음 32건의 경고를 보여 준다. 투명 재질, 실루엣 면적, 다른 가까운 부품의 의도적 가림은 직접 판단해야 한다. 의심되는 프레임은 interaction.preview로 확인한다.

```python
result = studio.delivery.duplicates(["Bolt1", "Bolt2"])
```

단순 Principled 재질과 지원하는 동일 메시를 공유할 수 있는지 검사한다. 원본을 변경하지 않는다. 링크된 데이터, 애니메이션 재질, 스킨, 커스텀 노멀, 임의 속성, 선택되지 않은 옵션에 따라 재사용이 제한된다. 최적화 수치는 후보 개수이며 실제 파일 감소량이나 드로우콜을 보장하지 않는다.

```python
result = studio.delivery.bundle(
    "/absolute/new-folder/demo.blend",
    ["Prop", "HandLeft", "HandRight"],
    frame=24,
    preview_name="preview.png",
    optimize=True,
    tolerance=0.001,
)
```

- 이미 있는 폴더에 새 이름을 지정한다. 위 예제는 demo.blend, demo.glb, preview.png를 만든다. 어떤 파일도 덮어쓰지 않는다.
- 게임 출력 단계에서만 안전하게 비교할 수 있는 메시와 재질을 일시 공유한다. 외형이 다르거나 공유를 원하지 않으면 optimize=False로 호출한다. 편집용 사본에는 원래 객체 데이터를 유지한다.
- 활성 씬의 2~2,400프레임과 표식 1~128개를 지원한다. 단일 애니메이션 클립을 출력한 뒤 새 Blender를 백그라운드에서 시작해 모든 프레임의 표식 월드 위치를 비교한다. 외부 검사 제한 시간은 120초다. 경로는 두 프로세스 모두 읽을 수 있어야 한다.
- 제출 전에 위치 오차, 클립 수와 길이, 메시가 있는지 확인한다. 이 과정은 모든 표면의 변형, 재질과 엔진별 동작까지 검사하지 않는다.
- 파일은 같은 파일 시스템의 임시 폴더에서 만들고, 하드 링크를 통해 새 이름으로 게시한다. 지원하지 않는 파일 시스템에서는 실패할 수 있다. 실행 중단 후에는 남은 파일을 먼저 확인한다. 외부 참조가 있으면 별도 보관한다.
- 검증 단계는 기존 씬에 파일을 다시 불러오지 않는다. 내보내기와 미리보기 도중 Blender가 실행하는 타사 콜백과 강제 종료의 부수 효과까지 되돌리지는 않는다.

## 개발 검증

```sh
"$BLENDER_PATH" --background --factory-startup --disable-autoexec --python-exit-code 1 --python tests/integration_delivery.py
```

[독립 실험](../benchmarks/README.md)과 [배포 절차](release.md)는 분리되어 있다. 외부 Codex 사용량이 발생하는 실험을 일반 CI에서 자동 실행하지 않는다.
