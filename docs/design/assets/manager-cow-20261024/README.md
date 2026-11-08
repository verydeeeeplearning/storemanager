# 소 매니저 제작 원본

사용자가 `cow-manager-concept.png`의 방향을 선택했습니다. `cow-manager-front.png`를 실제 로컬 3D 생성 입력으로 사용했습니다. 외형 이미지와 재질 그림은 내장 Imagegen으로 만들었고, 최종 입체 기하는 Microsoft TRELLIS-image-large를 로컬 RTX 4070 Laptop에서 생성했습니다.

## 파일

- `cow-manager-concept.png`: 승인된 전신·회전 방향·표정 시안입니다.
- `cow-manager-front.png`: 로컬 생성에 사용한 정면 입력입니다.
- `cow-material-front.png`: 생성된 기하에 맞춘 전면 재질 그림입니다.
- `cow-material-front-no-glasses.png`: 실제 3D 안경과 중복되지 않도록 그림의 안경만 지운 전면 재질입니다.
- `cow-material-back.png`: 뒷면의 앞주머니·흰 타원 오류를 고친 재질입니다.
- `cow-web-surface.glb`: 가볍게 줄이고 재질을 구운 몸 표면입니다. 최종 관절과 별도 눈·안경은 앱의 제작 스크립트에서 더합니다.
- `cow-authoring-source.zip`·`authoring-source.json`: 로컬 제작 스크립트, 원본 메시, 환경·모델·코드 버전과 Windows 어댑터입니다. 모델 가중치와 가상환경은 포함하지 않습니다.

## Imagegen 제작 지시

최초 시안은 따뜻한 갈색 소, 크림색 이마 무늬와 짧은 뿔, 얇은 안경, 갈색 눈, 청록색 조끼와 아이보리 셔츠를 가진 자연스러운 애니메이션 캐릭터를 요청했습니다. 점토·플라스틱 인형·로봇 느낌을 피하고, 정면·측면·후면과 집중·생각·미소 표정을 같은 인물로 표현하도록 했습니다.

정면 입력은 같은 외형을 유지한 중립 A자세 한 장입니다. 양팔과 다리를 몸에서 조금 떼어 입체 생성과 관절 작업에 사용할 수 있게 했습니다. 실제 모델 생성 뒤 전면 재질 보정에서는 렌더의 카메라·실루엣·옷 경계를 유지하면서 눈·털·천의 표현을 승인 시안에 맞추도록 요청했습니다.

전면 재질의 마지막 편집은 **안경 테·다리·브리지만 제거하고 눈의 위치·크기와 나머지 모습을 유지**하는 지시였습니다. 최종 모델의 안경을 없앤 것이 아닙니다. 별도 3D 안경과 재질 그림의 안경이 겹치지 않게 하기 위한 편집입니다.

후면 재질의 마지막 편집은 **정확한 뒷모습을 유지하고, 잘못된 앞주머니를 등 조절끈·작은 버클로, 엉덩이의 흰 타원을 연속된 갈색 털로 바꾸는 것**이었습니다. 카메라·전신 위치·팔다리·꼬리·의상 경계를 유지하도록 요청했습니다.

## 재생성

웹용 원본 표면이 있으면 저장소 루트에서 `node web/scripts/build-manager-avatar.mjs`와 `node web/scripts/render-manager-avatar.mjs`를 순서대로 실행합니다. 생성 모델을 다시 실행하지 않고도 같은 몸 표면에 관절·눈·안경·여섯 동작과 정지 그림을 만들 수 있습니다.

신경망 생성부터 재현하려면 제작 소스 ZIP을 저장소 루트 기준 경로로 풀고, 별도 Python 3.11 환경과 기록된 PyTorch/CUDA 패키지를 사용합니다. TRELLIS 저장소의 기록된 commit에 `trellis-windows.patch`를 적용합니다. 패치는 이미지 생성에 불필요한 텍스트 경로의 선행 import를 제외하고, FlexiCubes의 모양 검증을 같은 조건의 Windows 검사로 유지합니다. `local_trellis.py`는 모델을 한 단계씩 GPU에 올립니다.

`simplify_trellis.py`는 Blender 4.5.4와 NumPy 1.26.4의 별도 환경에서 실행합니다. `bake_reference.py`는 생성 표면에 전·후면 재질을 굽고 `cow-web-surface.glb`의 바탕을 만듭니다. 실행 환경은 제품 Python 환경과 분리합니다. 생성한 메시를 검사하지 않고 자동으로 운영 앱에 배포하지 않습니다.

초기 윤곽 복원·TripoSR 후보와 클라우드 TRELLIS.2 미리보기는 제작 과정의 비교 이력입니다. 최종 GLB의 기하로 사용하지 않았습니다. 얼굴 접합·옆면 재질과 실제 휴대전화 성능은 추가 보완·인수 대상입니다.


## 2026-10-24 눈·안경 적합 보완 v6

현재 제작 원본은 `cow-web-surface-v6.glb`, 제작 기록은 `authoring-source-v6.json`과 `cow-authoring-source-v6.zip`입니다. 앞의 `cow-web-surface.glb`·기존 제작 ZIP은 v4/v5 이력으로 보존합니다.

승인된 `cow-material-front-no-glasses.png`를 입력해 같은 로컬 TRELLIS 모델과 seed로 새 표면을 만들었습니다. 이 생성본의 앞뒤 방향이 기존 생성본과 반대여서 정규화 때 Y축 기준 180도를 보정합니다. 얼굴에 안경 자국이 없는 표면을 사용하며, 별도 눈알을 덧붙이지 않습니다. 눈 주변 표면만 세분하고 기존 전·후면 이미지로 재질을 굽습니다.

제작 소스의 `local_trellis_face_v6.py` → `simplify_face_v6.py` → `bake_face_v6.py`를 순서대로 실행합니다. Blender 단계는 앞의 별도 bpy/NumPy 환경을 사용합니다. 굽힌 표면을 `cow-web-surface-v6.glb`로 복사한 뒤 웹 제작·정지 그림 스크립트를 실행합니다. 웹 제작 스크립트는 얼굴에 맞춘 안경과 위·아래 눈꺼풀의 변형을 추가합니다. 눈꺼풀 색은 피부 재질에서 가져온 정점 색이며, UV 아틀라스의 서로 다른 조각 사이를 보간하지 않습니다.

이번 생성은 53.28초, 최대 GPU 메모리 6,223.8MiB를 사용했습니다. 생성 프로세스는 끝났으며 웹에 생성 모델을 포함하지 않습니다. 얼굴의 겹침과 안경 간격을 보완했지만 뿔·털·옷깃·뒤통수의 거친 생성 표면은 별도 마감 대상입니다.


## v7 동작 제작

`authoring-source-v7.json`과 `cow-authoring-source-v7.zip`에 몸통 단순화·뒤통수 보완 뒤의 표면·UV·재질을 보관합니다. `cow-arm-weights-v7.json`은 제작용 Blender의 닫힌 임시 표면에서 계산한 팔 가중치입니다. 제품 모델의 얼굴 표면은 원본과 대조해 유지합니다.

v7을 다시 묶으려면 W에서 `node web/scripts/build-manager-avatar.mjs`를 실행합니다. `cow-web-surface-v7.glb`, 팔 가중치, 런타임 카탈로그와 제작 스크립트를 사용합니다. 정지 그림은 `node web/scripts/render-manager-avatar.mjs`, 전체 자세 검토는 `node web/scripts/review-manager-motions.mjs`입니다. 운영 웹에는 제작 도구·생성 모델을 포함하지 않습니다.

제품의 실제 연결·검증·미완료 범위는 [구현 기록](../../../release/plan71/runs/manager-motion-implementation-20261024/implementation.md)을 따릅니다. 48종 파일의 존재를 실제 Agent·실기기 인수로 읽지 않습니다.
