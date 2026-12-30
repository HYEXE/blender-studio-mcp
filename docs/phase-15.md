# 1.0.0 제품 촬영과 장시간 작업

## 권장 경로

새 가상 환경에서 1.0.0을 설치하고 [기본 설정](../README.ko.md)을 적용한다. Blender Lab MCP 1.0.3과 애드온은 별도로 실행한다. 신뢰하는 작업 사본에서만 `STUDIO_TRUSTED=1`, `STUDIO_PROFILE=production`, `STUDIO_TASK=asset`을 사용한다. 파일과 장면의 안전성은 사용자가 관리한다. 세 도구의 이름은 search, execute, observe다.

| 상황 | 방법 |
|---|---|
| 빠른 검토 | `result = studio.interaction.preview(1)` |
| 렌즈나 작은 각인만 확인 | `result = studio.interaction.preview(1, region=(.25, .25, .5, .5))` |
| 동기 저장 | `result = studio.product.deliver('/absolute/output/product.blend')` |
| 장시간 촬영, 재접속 | 아래 전용 디렉터리를 설정하고 ID로 저장을 요청한다. |

### 한 번의 렌더로 노출 후보 비교

product.deliver는 각 카메라에서 Cycles를 한 번 실행한다. 기본 correct=True를 그대로 두면 클리핑, 그림자와 국소 대비를 평가한다. 보정이 필요한 경우 메모리에 남은 Render Result에 다른 노출을 적용해 PNG로 다시 저장한다. 두 번째 광선 계산은 하지 않는다. 초기 노출 기준 ±3 EV 이내에서 최대 세 후보를 시험한다. 새 후보의 손실이 직전 최선보다 낮을 때만 바꾼다. 원본 장면의 렌더 설정과 노출은 복원한다. 저장한 장면에는 Hero를 활성화하고 선택한 노출을 반영한다.

- shots의 correction_enabled는 자동 보정 허용 여부이며 실제 보정 여부는 retry.accepted에 있다. retry가 없으면 후보가 필요하지 않았거나 자동 보정을 사용하지 않은 것이다. 남은 경고는 quality.warnings에서 확인한다.
- 손실 함수의 개선은 가독성이나 미적 완성도를 보장하지 않는다. 의도적으로 노출을 고정할 때만 correct=False를 쓴다. 두 카메라의 밝기를 별도로 비교하므로 컷 간 노출이 달라질 수 있다. [관심 영역과 경고](phase-14.md)를 참고한다.
- interaction.preview의 기본 폭은 480px, 샘플은 4다. 기존 폭과 샘플은 width=640, samples=5로 지정한다. region은 좌하단 기준 정규화한 x, y, 폭, 높이다. 큰 PNG는 재렌더 대신 작은 사본으로 변환한다. 최종 저장 파일의 크기는 유지한다.
- 열린 Blender 파일에 마지막 미리보기 한 장을 보관한다. 프레임, 뷰 레이어, 카메라, 출력 크기, 렌더 조건 및 관심 영역을 비교하고 의존성 그래프가 갱신되면 폐기한다. cached=True는 광선 계산을 생략한 경우다. 외부 파일 교체나 시간 의존 효과처럼 Blender가 변경을 감지하지 못하는 경우 reuse=False로 새로 계산한다. 클라이언트로 보내는 중복 이미지 억제는 별도다.

## 장시간 촬영 전용 설정

신뢰된 production / asset 서버에만 `STUDIO_JOB_DIR`을 추가한다. 설정하지 않으면 기존 동기 호출 방식이 유지된다. 다른 사용자가 쓸 수 없는 로컬 절대 경로를 사용하고, 재접속할 때에도 같은 경로를 사용한다. 백그라운드 프로세스는 BLENDER_PATH의 Blender를 실행한다. 출력 폴더는 사전에 만들어 둔다. 원격 브리지와 네트워크 드라이브, 외부 스크립트나 자동 실행이 필요한 장면은 지원 대상으로 보지 않는다. 상대 경로 에셋은 먼저 패킹한다.

```toml
[mcp_servers.blender_studio.env]
STUDIO_PROFILE = "production"
STUDIO_TASK = "asset"
STUDIO_TRUSTED = "1"
STUDIO_JOB_DIR = "/absolute/private/studio-jobs"
BLENDER_PATH = "/absolute/path/to/blender"
STUDIO_BACKEND = "/absolute/path/to/blender-mcp"
```

### 1. 새 작업 제출

Hero와 Macro가 준비된 장면에서 execute에 다음 JSON을 전달한다. 일반 code와 함께 사용할 수 없다.

```json
{
  "job_id": "dial-001",
  "delivery": {
    "path": "/absolute/output/dial.blend",
    "width": 960,
    "height": 640,
    "samples": 24
  }
}
```

소문자로 시작하는 1~48자의 소문자·숫자·밑줄·하이픈 조합을 쓴다. 첫 요청은 장면의 사본을 저장한 뒤 독립 프로세스를 시작한다. 이 첫 스냅샷 자체는 동기 작업이다. 같은 ID와 옵션을 재전송하면 새 촬영을 시작하지 않고 기존 상태를 반환한다. 같은 ID의 다른 옵션은 거절한다. 원본을 편집한 뒤 새 버전을 촬영하려면 새 ID와 비어 있는 다른 출력 경로를 쓴다.

### 2. 조회와 결과 수령

observe에 다음 JSON을 보낸다. wait_seconds는 0~20초다. 응답이 끊어져도 같은 디렉터리로 재접속하고 ID부터 조회한다.

```json
{"job_id": "dial-001", "wait_seconds": 5}
```

- snapshot, starting, queued, rendering, publishing 단계를 거친다. rendering 중 progress.camera는 현재 촬영하는 카메라 이름이다. 실시간 백분율은 제공하지 않는다.
- completed는 저장한 파일 크기와 촬영·보정 결과를 포함한다. 완료 기록이 남아도 사용자가 원본을 옮기거나 삭제하면 파일이 복원되지는 않는다.
- failed, cancelled, interrupted는 자동 재시작하지 않는다. 작업 폴더의 상태와 worker.log, 실제 출력 파일을 확인한다. 중단 시점에 따라 일부 파일이 남을 수 있다. 전원 차단에 대한 트랜잭션 보장은 없다.

### 3. 취소

execute에 다음 JSON을 전달한다.

```json
{"cancel_job": "dial-001"}
```

같은 전용 폴더에서는 렌더 작업 하나씩 진행한다. 대기 중 취소하거나 렌더 중 전용 자식 Blender만 종료할 수 있다. 파일 게시가 시작되면 취소로 되돌리지 않는다. 단일 작업의 렌더 제한은 1시간이고 대기열 순서와 대기 시간은 보장하지 않는다. 이 기능은 별도 제출한 두 사진과 .blend 저장에만 적용된다. 일반 Python 실행, 기존 동기 저장과 외부 애드온 전체를 중지하지 않는다.

### 저장 및 보안

전용 폴더에 원본 스냅샷과 요청·상태·로그를 보관한다. 결과물에는 경로, 패킹한 에셋, 외부 자료가 포함될 수 있다. 저장소에서 제외하고 공유하지 않는다. 자동 정리하지 않으므로 종료 상태와 결과를 확인한 뒤 필요 없는 폴더만 수동으로 정리한다. 사용한 작업 ID의 폴더를 삭제하면 그 ID의 중복 방지 기록도 사라진다. 자동 스크립트 실행 비활성화와 해시는 OS 격리나 출처 인증을 제공하지 않는다. 네트워크 공유나 신뢰하지 않는 파일에는 사용하지 않는다.

[실제 Blender 검증](../tests/integration_jobs.py) · [동일 장면 대조 실험](../benchmarks/README.md#phase-15)
