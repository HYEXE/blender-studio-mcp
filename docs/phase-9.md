# 9단계 · 여러 캐릭터의 소품 인계와 독립 제작 평가

0.9.0rc1은 기존 세 도구를 유지한다. 환경 변수 `STUDIO_PROFILE=production`, `STUDIO_TASK=interaction`으로 시작하면 두 캐릭터 사이의 접촉을 다루는 SDK 사용법을 찾아볼 수 있다. 읽기 전용이 기본이다. 코드 실행은 신뢰하는 로컬 테스트 씬에서만 `STUDIO_TRUSTED=1`로 허용한다. Production의 execute는 로컬 Python 코드 실행 권한을 갖는다.

## 소품 인계

먼저 소품 자체의 위치와 회전을 키프레임으로 설정한다. 양쪽 잡는 위치에 각각 소품의 자식 Empty를 만들고, 손의 중심이나 손을 운반할 Empty를 두 개 준비한다. 손의 초기 위치는 물건을 놓았을 때의 자유 자세다. 손과 잡는 위치는 서로 다른 오브젝트여야 한다. 기존 애니메이션이나 제약이 없는 손 루트를 사용한다.

```python
from studio import interaction

markers = ("Grip_A", "Grip_B", "Socket_A", "Socket_B")
result = interaction.handoff(*markers, 1, 45, 52, 96, ease=12)
```

- 1~52프레임은 주는 쪽이 소품의 A 지점을, 45~96프레임은 받는 쪽이 B 지점을 추적한다. 45~52프레임은 양쪽 모두 잡는다. 접근과 이탈은 부드러운 곡선으로 보간한다.
- 월드 좌표를 샘플링한 뒤 손의 부모 변환과 부모 역행렬을 반영한다. 새 로컬 위치 키를 매 프레임에 굽는다. 움직이는 부모는 일반 오브젝트 부모만 지원한다. 제약, 잠긴 변환이나 기존 액션이 있는 대상을 거절한다.
- 인계 시 접촉 검사를 수행한다. 실행 실패 시 추적한 새 액션을 정리하고 원래 변환을 복원한다. 외부 콜백이나 Blender 프로세스 종료는 복구하지 않는다.

## 팔과 발 검증

```python
result = studio.interaction.reach(
    "Upper_A", "Lower_A", "Shoulder_A", "Grip_A", (-0.7, -0.4, 0.1), 1, 96
)
```

두 팔 부품은 각각 로컬 Z축을 따라 만들고 원점을 길이의 중앙에 둔다. 부모가 없는 새 메시를 사용한다. 관절의 굽힘 방향은 월드 공간의 pole 점으로 정한다. 팔을 늘리지 않고 도달할 수 없는 경우 문제 프레임과 함께 거절한다. 길이와 회전축을 바꾸거나 물체 궤적을 수정한 뒤 다시 검사한다.

```python
result = studio.interaction.audit(
    "Grip_A",
    "Grip_B",
    "Socket_A",
    "Socket_B",
    1,
    45,
    52,
    96,
    feet=["Sole_A_L", "Sole_A_R", "Sole_B_L", "Sole_B_R"],
    tolerance=0.005,
)
```

최대 접촉 지점 오차, 누락 프레임 수, 인계 전후의 자유 손 거리, 소켓 중점의 이동 거리, 밑창의 바닥 침범과 접지 중 이동량을 반환한다. 오브젝트 원점 기준이므로 표식을 실제 접촉면에 배치한다. 손가락 메시의 접촉, 소품이 보이는지, 외형 품질은 렌더로 추가 확인한다.

## 카메라와 게임 출력

`result = studio.interaction.preview(49, width=640, samples=5)`는 현재 카메라의 해당 프레임을 MCP 이미지로 반환한다. 원래 시각, 해상도 배율, 파일 형식과 경로, 샘플 수를 복원한다. 큰 미리보기는 폭을 줄인다.

`result = studio.interaction.export_scene('/absolute/new-file.glb')`는 활성 씬의 전체 타임라인을 하나의 GLB 클립으로 내보낸다. 기존 파일을 덮어쓰지 않는다. 애니메이션이 여러 오브젝트 액션으로 나뉜 경우 개별 액션 재생 문제를 줄이기 위한 방식이다. 내보내기 후에는 별도 Blender에서 다시 열어 시간과 위치를 비교한다. 이 함수는 독립 세션 종료 후 내보내기 검증을 바탕으로 추가했다.

## 수정된 단계부터 다시 만들기

기존 [8단계 제작 순서](phase-8.md)에 `reuse_prefix(stages, source, destination)`를 추가했다. 새 코드와 동일한 선행 단계들의 체크포인트를 해시와 함께 검증하고 새 폴더로 복사한다. 이전 결과는 바꾸지 않는다. 일치하는 단계가 없으면 None을 반환한다. 반환값의 file을 별도 Blender에서 연 뒤 produce의 resume에 label을 전달한다. 이미 사용 중인 폴더로 덮어쓰지 않는다. 각 단계 코드에 필요한 입력을 포함한다. 외부 파일 변경, 숨겨진 상태나 후속 내보내기 파일은 자동 추적하지 않는다.

## 재현 자료

[공통 지시문](../benchmarks/workshop/prompt.md) · [평가 항목](../benchmarks/workshop/rubric.md) · [실행 방법](../benchmarks/README.md) · [실제 Blender 검사 코드](../tests/integration_interaction.py)
