# 1.0.0rc2 · 중단 복구와 실행 한도

이 후보는 기존 세 도구와 세 프로필을 유지한다. 자동 저장은 선택 기능이며 기본적으로 꺼져 있다. [이전 후보의 설치 및 출력 안내](phase-10.md)와 [보안 정책](../SECURITY.md)을 먼저 확인한다.

## 1. 신뢰하는 테스트 프로젝트에만 적용하기

현재 클라이언트 설정의 서버 환경에 아래 값을 추가한다. 장면과 외부 참조에 대한 접근 권한이 있는 로컬 환경에서 사용자 전용 절대 경로를 지정한다. 공개 저장소와 클라우드 동기화 폴더 밖에 둔다.

```toml
STUDIO_RECOVERY_DIR = "/absolute/private/path/to/studio-recovery"
STUDIO_RECOVERY_KEEP = "3"
STUDIO_MAX_EXECUTIONS = "0"
```

- 기존의 STUDIO_TRUSTED=1 세션에서만 복구 폴더를 사용한다. 읽기 전용 모드에서는 저장하지 않는다. 실행 중 설정 인자로 권한을 높일 수 없다.
- 서버별 session-* 하위 디렉터리에 새 복구 사본을 만든다. KEEP은 2~20이며 기본값은 3이다. 각 세션 내부에서 이 서버가 만들고 변경되지 않은 이전 세대만 정리한다. 다른 세션과 변경된 파일은 자동으로 지우지 않는다. 장기간 사용 시 누적 디스크 사용량을 확인한다.
- MAX_EXECUTIONS는 한 서버 세션의 외부 execute 호출 한도다. 기본 0은 무제한이다. 검증을 거쳐 전달하는 요청부터 계산하며 오류 응답도 한 번에 포함된다. 한도 초과 시 Blender로 보내기 전에 거절한다. search와 observe는 별도다. 이 기능은 모델 사용량이나 내부 Python 작업량을 통제하는 과금 한도가 아니다.

## 2. 저장 시점과 중단 동작

신뢰 모드에서 첫 실시간 코드 편집 전, 그리고 응답이 정상인 실시간 Python·SDK·steps 호출 이후에 Blender 사본을 저장한다. Python으로 수행한 조회도 변경 가능성이 있어 저장할 수 있다. 사전 검사, 다른 파일을 여는 CLI 작업, 화면 탐색과 observe에는 적용하지 않는다. 첫 저장이 실패하면 편집을 시작하지 않는다. 편집 후 저장에 실패하면 편집이 이미 완료됐음을 오류로 알린다. 호출이 중단돼도 쓰기를 다시 보내지 않는다.

사본의 크기와 SHA-256을 기록한 JSON이 완료된 이후에만 복구 후보가 된다. Blender가 중간에 종료되면 미완성 파일은 무시한다. 정상 응답은 미술적 품질과 데이터 정확성을 보장하지 않는다. 해시는 신뢰할 수 없는 외부 파일의 안전성을 보증하지 않는다. 동시에 같은 씬을 다른 프로세스로 편집하지 않는다.

## 3. 복구하고 확인하기

```sh
blender-studio-recover /absolute/private/path/to/studio-recovery/session-EXAMPLE
blender-studio-recover /absolute/private/path/to/studio-recovery/session-EXAMPLE --output /absolute/new-copy.blend
```

첫 명령은 가장 최근의 온전한 기록과 건너뛴 손상 기록을 출력한다. 두 번째는 새 파일을 만든다. 원본이나 복구 세션의 기존 내용은 덮어쓰지 않는다. 복사본은 별도 Blender에서 열어 마지막 승인된 변경과 필요한 외부 리소스를 확인한다. 활성 파일의 자동 교체나 미확인 작업 재실행은 하지 않는다. 에셋 파일, 외부 상대 경로, 시뮬레이션 캐시, Python 변수, 다른 프로세스 상태는 이 사본에 포함되지 않을 수 있다. 디스크 장애나 정전까지 보장하지 않는다.

## 4. 비용과 미리보기

interaction.preview는 PNG가 750,000바이트를 넘으면 크기를 줄여 최대 세 번까지 렌더한다. 크기 축소가 불가능하거나 한도 안에 들지 않으면 실패한다. 호출자의 원래 프레임, 렌더 경로와 설정을 복구한다. 반복 작업에는 낮은 요청 폭과 적은 샘플 수를 권장한다. production에서 현재 장면은 observe의 빈 인자로 조회하고, 특정 대상은 실제 오브젝트 이름을 전달한다.

## 5. 검증

```sh
uv sync --locked
uv run --locked python -m unittest discover -s tests
uv run --locked python tests/integration_recovery.py
```

마지막 명령은 Blender 실행 경로와 공식 애드온이 필요하다. 임시 씬을 연 자식 프로세스만 편집 중 중단하고, 마지막 확인본을 새로운 Blender에서 다시 연다. 광범위한 실험은 [분야별 반복 평가](../benchmarks/README.md)에 따로 설명했다. 자동 CI는 모델 세션을 실행하지 않는다.

## 배포

서버와 SDK는 [GPL-3.0-or-later](../LICENSE)를 적용합니다. 같은 이름의 실행 파일과 충돌하지 않도록 [설치 안내](../README.ko.md)에 따라 전용 가상 환경에서 실행하세요.
