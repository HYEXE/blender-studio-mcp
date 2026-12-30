# 제품 사진 자동화 · Studio 1.0.0rc3

실제 Blender 안에서 형상과 재질을 만들고, 제품 크기로 촬영 구도를 계산한 뒤 전체 사진과 접사를 함께 저장한다. 외부 MCP 도구는 그대로 3개다. SDK는 18개 모듈과 66개 공개 함수를 제공한다.

## 첫 실행

1. 새 기본 씬을 사용자 전용 폴더에 저장한다. 기존 작업 중인 씬에서 실행하지 않는다.
2. 신뢰할 수 있는 클라이언트에서만 `STUDIO_TRUSTED=1`을 설정한다. `production` 프로필의 `asset` 작업에서 `search({"query":"photo"})`로 함수와 예제를 얻는다. 기본 `full`에서는 `scope="sdk"`와 개별 함수 이름을 쓴다.
3. [광학 부품 예제](../examples/studio_optics.py)를 확인하고 코드 전문을 production의 execute에 code로 전달한다. full에서는 action을 sdk로 설정한다. Blender 실행 환경의 studio 모듈은 해당 호출에서만 유효하다.
4. optics-study 폴더에서 편집 가능한 optics.blend, 전체 사진 hero.png, 접사 macro.png를 확인한다. 재실행 전에는 다른 빈 작업 폴더를 사용한다.

## 모델과 촬영

| 함수 | 입력과 동작 |
| --- | --- |
| `photo.ring` | 반지름, 내경의 절반, 높이는 장면 단위다. diamond, flute, plain 무늬를 막힌 단면의 중공 메시로 만든다. relief는 외경의 반지름 안쪽으로 홈을 판 깊이다. |
| `photo.lens` | 뒷면 중심, 반지름, 돌출 높이와 가장자리 두께를 지정한다. 구면은 axis 방향으로 볼록해진다. 유리 셰이더와 박막 코팅을 붙인다. |
| `photo.finish` | brushed, leather, rubber, glass, paint, ceramic 중 하나를 지정한다. 기존 메시의 첫 번째 재질을 교체한다. grain은 패턴 크기이고 wear는 표면 거칠기의 변동 강도다. |
| `photo.rig` | 화면 종횡비를 먼저 지정하고 배경을 제외한 메시 목록을 전달한다. 투영 영역과 여백에 맞춰 카메라를 놓고 활성화한다. 선택적으로 면광원 3개를 추가한다. 접사는 별도 부품만 넣고 lights=False를 쓴다. |
| `photo.audit` | 현재 활성 카메라에서 계산한 여백, 잘림 여부와 메시 오류 개수를 돌려준다. 가림, 재질의 사실성, 미적 품질은 이미지에서 따로 확인한다. |
| `photo.capture` | 새 절대 경로에 PNG를 출력한다. 축소 시험 렌더에서 휘도 95백분위와 하이라이트 포화를 읽어 ±2 EV 이내로 한 번 조정한다. auto=False는 수동 노출을 그대로 사용한다. |
| `photo.stills` | 서로 다른 두 카메라가 필요하다. 렌더와 저장이 모두 끝나면 같은 폴더에 .blend, hero.png, macro.png를 새 파일로 공개한다. 원본 씬의 카메라와 렌더 설정은 복원하고 저장본에는 Hero 설정을 남긴다. |

두 구도의 노출은 따로 측정한다. Macro 설정은 반환값의 shots[1].exposure를 참조한다. 카메라 간 밝기를 고정하려면 auto=False를 지정한다. 카메라나 조명 생성과 메시 편집은 장면에 남는다. 각도를 바꾸기 전에 기존 카메라와 조명을 확인한다. 절대 경로의 기존 파일을 덮어쓰지 않는다. 같은 파일시스템에서 하드 링크를 지원하는 로컬 폴더가 필요하다. 저장본은 외부 자료를 자동으로 패킹하지 않는다.

구면 모델은 시각화용이다. 실제 광학 설계, 치수 공차, 금속의 물리적인 손상이나 지문을 모사하지 않는다. 가죽은 Voronoi 범프, 금속 결은 변형한 노이즈, 사용 흔적은 거칠기 변화로 표현한다. 센서가 매우 작거나 유리·배경이 화면 대부분을 차지하면 자동 노출 결과를 직접 검토한다. 결과를 신뢰할 수 없는 파일과 함께 실행하지 않는다.

## 검사

[동일 요청 반복 실험](../benchmarks/README.md#phase-12)과 SDK 회귀 검사는 별도로 실행한다. 설치본의 STUDIO_CANDIDATE와 BLENDER_PATH를 지정한 다음 아래 명령을 사용한다.

```sh
uv run --locked python -m unittest discover -s tests
uv run --locked python tests/integration_photo.py
```

테스트는 임시 Blender에서 6개 마감재와 3종 링, 구면 렌즈, 자동 프레이밍, 노출 조정, 덮어쓰기 거부와 설정 복원을 점검한다.
