"""추적 트리에 실리는 이진 자산의 크기를 현재값에 고정한다 (2026-09-05, NOISE-1·NOISE-5).

## 🔴 무엇이 문제였나

감사 실측(2026-09-04) 기준으로 추적 트리는 177.5MB 였고 그중 67.2% 가 **어디에서도 참조되지
않는** 디자인 렌더 한 묶음이었다. `archive/design/캐릭터/Graphics/` 아래 79개 파일이 111MB 였고,
`docs/biz/` 아래 시연 캡처 44개가 13.8MB 였다. 두 묶음 모두 산출물이지 입력이 아니다.

이 부피는 조용히 비용을 만든다. 새로 clone 하는 사람과 CI 잡은 매번 그 바이트를 받고,
`git grep` 과 파일 탐색은 그만큼 느려진다. 그런데 **아무 테스트도 이것을 재지 않았으므로**
부피가 늘어나는 순간을 알아챌 자리가 없었다.

## 🔒 이 센서가 보는 것

두 가지를 현재값에 고정한다.

먼저, 추적된 이진 자산의 **합계 바이트**다. 실측 2026-09-05 기준 71개 20.14MB 이고
상한을 25MB 로 뒀다(2026-10-08 에 30MB 로 올렸다. 아래 '상한을 올린 이력' 참조).
다음으로, **단일 파일 크기**다. 현재 최대는 2.88MB 이고 상한을 4MB 로
둔다. 합계만 보면 큰 파일 하나가 작은 파일 여럿을 지우고 들어올 수 있으므로 둘 다 본다.

⚠️ **참조 여부는 보지 않는다.** 남은 51개는 어느 텍스트 파일에서도 이름이 불리지 않지만
회의 산출물(`.pptx`·`.docx`·`.xlsx`)과 캐릭터 디자인 원본이고 합쳐서 3.8MB 다. 참조를
요구하면 면제 51건을 등재해야 하는데, 그 대장은 크기 문제를 풀지 못하면서 소음만 늘린다.
여기서 잡는 것은 *"참조되는가"* 가 아니라 *"부피가 다시 늘어나는가"* 하나다.

## 상한을 올리려면

파일을 지우거나, 이 파일의 상한을 근거와 함께 올린다. 상한을 올릴 때는 **무엇을 왜 실었는지**
커밋 메시지에 적는다. 상한을 말없이 올리는 것은 이 센서를 지우는 것과 같다.

## 상한을 올린 이력

### 2026-10-08 PLAN_70 Phase 3 (25MB 에서 30MB)

센서가 만들어진 커밋 `7de79726`(2026-09-05)의 추적 트리와 HEAD 를 `git ls-tree -r -l` 로 직접 다시
재서 비교했다. 71개 20.14MB 가 149개 25.34MB 가 되어 상한 25MB 를 넘었다.

| 구분 | 경로 | 파일 | 바이트 |
|---|---|---|---|
| 늘어남 | `docs/research/assets` | 27개 | 5.01MB |
| 늘어남 | `docs/release/plan68` 증거 화면 | 75개 | 4.74MB |
| 늘어남 | `docs/design/assets` | 1개 | 1.81MB |
| 줄어듦 | `docs/biz/청솔로9_미팅_20260822` | 25개 | 6.36MB |

늘어난 파일은 모두 2026-09-05 이후 추가된 103개(합계 11.56MB)이고, 줄어든 25개를 빼면 순증가는
5.2MB 다. 새 상한 30MB 는 현재값 25.34MB 에 약 4.7MB 의 여유를 준다. 단일 파일 상한 4MB 는 그대로
두며 현재 최대는 2.88MB 다.

사용자가 2026-10-08 에 '파일은 지우지 않고 상한만 올린다'고 정했다. 연구 자료 이미지와 PLAN_68
증거 화면은 문서가 참조하는 산출물이라 지우지 않는다. 다음에 상한을 올릴 때도 이 이력에 같은
방식으로 한 절을 더한다.

### 2026-10-17 PLAN71 개발 인계 (30MB에서 70MB)

다른 PC에서 이어가기 위해 사용자가 W의 누적 구현과 증거 push를 요청했습니다. 이전
`e036b9b1`과 인계 커밋 `5b4b157a`의 추적 경로를 NUL 구분자로 읽고 현재 파일 크기를 재었습니다.
기존 149개·26,568,076바이트(25.34MB)에서 536개·65,500,599바이트(62.47MB)가 됐습니다.

- `docs/release/plan71`: 화면·인수 검증 증거 391개, 39,106,672바이트가 추가됐습니다.
- `docs/release/plan68`: 4개·175,793바이트가 줄었습니다.
- `web/app/fonts`: 현재 제품 문구로 다시 만든 서브셋이 1,644바이트 늘었습니다.

증거를 보존한 개발 인계와 기존 파일 보존 결정을 따릅니다. 상한 70MB는 현재값에 약 7.5MB의
여유를 둡니다. 단일 파일 상한 4MB는 유지하며 현재 최대는 3,017,010바이트(2.88MB)입니다.
실측 원본은 `docs/release/plan71/runs/r3b-r5-20261016/`의
`inventory-binary-footprint-20261017.json`입니다.
"""

from __future__ import annotations

import subprocess
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[2]

# 이진 자산으로 세는 확장자. 텍스트 소스(`.svg`·`.md`)는 제외한다.
# `.svg` 는 손으로 고칠 수 있고 diff 가 읽히므로 여기서 말하는 부피 문제가 아니다.
_BINARY_SUFFIXES = frozenset(
    {
        ".png",
        ".jpg",
        ".jpeg",
        ".gif",
        ".webp",
        ".bmp",
        ".ico",
        ".pdf",
        ".mp4",
        ".mov",
        ".zip",
        ".psd",
        ".pptx",
        ".xlsx",
        ".docx",
        ".woff",
        ".woff2",
        ".ttf",
        ".otf",
    }
)

# 🔒 실측 2026-09-05: 71개 / 20.14MB / 최대 단일 2.88MB.
#    실측 2026-10-08: 149개 / 25.34MB / 최대 단일 2.88MB. 합계 상한은 25.0 에서 30.0 으로
#    올렸다(근거는 위 docstring '상한을 올린 이력').
_TOTAL_CEILING_MB = 70.0
_SINGLE_FILE_CEILING_MB = 4.0

_MB = 1024 * 1024


def _is_binary_asset(path: str) -> bool:
    """🔒 판정을 함수로 뽑아 둔다.

    정본 규칙 안에 확장자 검사를 인라인으로 두면 아래 대조가 같은 판정을 **다시 적어**
    시험하게 되고, 정본이 무력화돼도 대조는 초록이다.
    """
    return Path(path).suffix.lower() in _BINARY_SUFFIXES


def _tracked_paths() -> list[str]:
    """추적된 파일 전체.

    🔴 `-z` 를 반드시 쓴다. 기본 출력은 비ASCII 경로를 따옴표로 감싸고 escape 하므로
       한글 경로가 그대로 읽히지 않는다. 이 레포에는 한글 경로가 수백 개 있다.
    """
    listed = subprocess.run(
        ["git", "ls-files", "-z"],
        capture_output=True,
        cwd=_ROOT,
        check=True,
    ).stdout
    nul = bytes(1)  # NUL 구분자. 소스에 escape 를 두지 않는다.
    return [chunk.decode("utf-8") for chunk in listed.split(nul) if chunk]


def _binary_assets() -> list[tuple[int, str]]:
    """(바이트, 경로) 목록. 인덱스에만 있고 실물이 없는 경로는 건너뛴다."""
    found: list[tuple[int, str]] = []
    for relative in _tracked_paths():
        if not _is_binary_asset(relative):
            continue
        absolute = _ROOT / relative
        if absolute.exists():
            found.append((absolute.stat().st_size, relative))
    return found


def test_the_listing_actually_reaches_the_repository() -> None:
    """🔒 양성 대조. 목록이 비면 아래 두 규칙이 공허하게 통과한다."""
    tracked = _tracked_paths()
    assert len(tracked) >= 2000, f"추적 파일을 {len(tracked)}개만 읽었다. 목록이 잘렸다"

    non_ascii = [p for p in tracked if any(ord(ch) > 127 for ch in p)]
    assert len(non_ascii) >= 50, (
        f"비ASCII 경로를 {len(non_ascii)}개만 읽었다. `-z` 없이 부르면 한글 경로가 "
        "escape 된 문자열로 와서 확장자 판정이 통째로 빗나간다."
    )

    assets = _binary_assets()
    assert len(assets) >= 30, f"이진 자산을 {len(assets)}개만 찾았다. 확장자 목록을 확인하라"


def test_the_extension_predicate_is_not_blind() -> None:
    """🔒 음성·양성 대조. **정본이 부르는 함수를 그대로 부른다.**

    판정을 따로 적어 시험하면 정본의 판정을 죽여도 이 대조는 통과한다.
    """
    assert _is_binary_asset("docs/x.PNG"), "대문자 확장자를 놓친다"
    assert _is_binary_asset("a/b/c.woff2"), "폰트를 자산으로 안 센다"
    assert not _is_binary_asset("docs/plans/PLAN_00_index.md"), "문서를 자산으로 센다"
    assert not _is_binary_asset("web/app/icon.svg"), "svg 는 텍스트 소스라 제외 대상이다"
    assert not _is_binary_asset("src/main.py"), "소스를 자산으로 센다"


def test_tracked_binary_assets_do_not_grow_past_the_frozen_ceiling() -> None:
    """🚨 **정본 RED**: 추적 이진 자산의 합계가 상한을 넘으면 안 된다.

    🔴 실측 2026-09-05. 정리 전 177.5MB 였던 추적 트리에서 참조되지 않는 렌더 123 개
       124.8MB 를 뺐고, 남은 이진 자산은 71개 20.14MB 다.
    """
    assets = _binary_assets()
    total_mb = sum(size for size, _ in assets) / _MB

    biggest = sorted(assets, reverse=True)[:5]
    detail = ", ".join(f"{path} {size / _MB:.2f}MB" for size, path in biggest)

    assert total_mb <= _TOTAL_CEILING_MB, (
        f"추적 이진 자산이 {total_mb:.2f}MB 로 상한 {_TOTAL_CEILING_MB}MB 를 넘었다 "
        f"(파일 {len(assets)}개). 큰 것부터: {detail}. "
        "산출물이라면 추적에서 빼고, 실어야 한다면 이 파일의 상한을 근거와 함께 올려라."
    )


def test_no_single_binary_asset_lands_past_its_own_ceiling() -> None:
    """🚨 **정본 RED**: 큰 파일 하나가 합계 상한 아래로 숨어 들어오면 안 된다.

    합계만 보면 작은 파일 여럿을 지우고 큰 파일 하나를 넣는 교환이 통과한다. 그 교환은
    합계를 지키면서도 clone 비용을 한 파일에 몰아 준다.
    """
    oversized = [
        (size, path) for size, path in _binary_assets() if size / _MB > _SINGLE_FILE_CEILING_MB
    ]

    assert not oversized, (
        f"단일 파일 상한 {_SINGLE_FILE_CEILING_MB}MB 를 넘는 자산이 있다: "
        + ", ".join(f"{path} {size / _MB:.2f}MB" for size, path in sorted(oversized, reverse=True))
        + ". 압축하거나 추적에서 빼라."
    )
