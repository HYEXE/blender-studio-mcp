# 1단계 검증 기록

macOS에서 Blender 5.3.1, blender-mcp 1.0.3, Python 3.13.5, Python MCP SDK 1.30.0으로 검증했습니다. 프로젝트는 기존 서버의 표준 입출력 인터페이스를 사용하며 기존 Python 소스와 Blender 애드온을 복제하거나 패치하지 않습니다.

## 도구 대응표

| Studio 요청 | 기존 도구 | 개수 |
|---|---|---:|
| search · api / manual / symbol | search_api_docs, search_manual_docs, get_python_api_docs | 3 |
| execute · python | execute_blender_code, execute_blender_code_for_cli | 2 |
| execute · workspace / space | jump_to_tab_by_name, jump_to_tab_by_space_type | 2 |
| execute · focus / focus_data | jump_to_view3d_object_by_name, jump_to_view3d_object_data_by_name | 2 |
| observe · scene / object | get_objects_summary, get_object_detail_summary | 2 |
| observe · datablocks / missing_files / libraries / paths / usage | get_blendfile_summary_ 아래 datablocks, missing_files, of_linked_libraries, path_info, usage_guess 및 각각의 _for_cli | 10 |
| observe · layout / window / area | get_screenshot_of_window_as_json, get_screenshot_of_window_as_image, get_screenshot_of_area_as_image | 3 |
| observe · thumbnail / render | render_thumbnail_to_path, render_viewport_to_path | 2 |
| **합계** | | **26** |

## 실측

- 동일한 MCP 클라이언트에서 양쪽의 tools/list를 요청했습니다. 도구 배열을 UTF-8 JSON으로 직렬화하고 불필요한 공백과 null 필드를 제외했습니다. 기존 26개는 18,911바이트, Studio 신뢰 모드 3개는 2,961바이트로 약 84.3% 감소했습니다. 서버 지침, 대화, 도구 호출 결과 및 모델 토큰 사용량은 이 수치에 포함하지 않았습니다.
- 백그라운드에서 19개 경로를 실행했습니다. 씬과 오브젝트 상세 응답, API 연산자 정의, 각 문서 검색의 1위 항목을 기존 서버와 대조했습니다. 파일 요약 다섯 종류는 실시간 응답 필드와 성공 상태, CLI 성공 상태를 확인했습니다. 모든 응답을 바이트 단위로 비교한 것은 아닙니다.
- 테스트용 Cube의 X 좌표를 0.5로 변경하고 StudioTeal 재질과 StudioEdge 베벨을 부여했습니다. 변경한 위치, 재질, 모디파이어를 재조회했습니다. 결과 이미지와 Blender가 기록한 파일의 바이트가 동일함을 검사하고 Cycles 썸네일과 렌더를 직접 확인했습니다.
- 별도 GUI 프로세스에서 7개 경로를 실행했습니다. 창 구성과 씬 이름, 작업 공간·영역 유형 이동, 오브젝트·데이터 기준 초점 이동, 전체 창 및 VIEW_3D 영역 PNG 반환을 확인했습니다.
- 실행 권한이 없는 요청, 정의되지 않은 필드, 존재하지 않는 오브젝트, Python 실행 오류를 MCP 오류로 반환하는지 검사했습니다. 단위 테스트 13개가 통과했습니다.

## 범위와 한계

기존 서버가 항상 필요합니다. 기본 모드에서는 기존 기능 중 조회만 허용합니다. API 문서는 기존 서버에 포함된 버전을 사용하며 Blender의 런타임 RNA를 재색인하지 않습니다. 여러 도구를 등록하는 클라이언트에서 양쪽 서버를 동시에 켜면 각 서버의 도구 목록이 별도로 남습니다. 이 단계에서는 다른 운영체제 및 외부 클라이언트, 별도 고수준 SDK, 자동 품질 검사, 강제 격리, 실제 모델 비용을 검증하지 않았습니다.
