#!/usr/bin/env python3
"""build.js 자체 검증 — 결함을 주입해 검사기가 실제로 잡는지 확인한다.

"ALL OK"는 검사기가 결함을 잡을 수 있을 때만 의미가 있다. 통과만 확인하면
아무것도 검사하지 않는 검사기와 구분되지 않는다.

사용:  python mutation_test.py
       NODE_PATH=<resvg 설치경로>/node_modules python mutation_test.py
"""

import os
import shutil
import subprocess
import sys

ROOT = os.path.dirname(os.path.abspath(__file__))
MUTANT = os.path.join(ROOT, "svg", "A-piehorn", "_MUTANT.svg")
ICO_DIR = os.path.join(ROOT, "ico")

MINIMAL = (
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 120 120" role="img"'
    ' aria-label="t"><circle cx="60" cy="60" r="30" fill="#D97757"/></svg>'
)


def real_a1():
    """실제 A1 시안을 읽어 온다 — 규격 이탈 검사는 '한 군데만 어긋난' 파일로 증명해야 한다."""
    with open(os.path.join(ROOT, "svg", "A-piehorn", "A1-face.svg"), encoding="utf-8") as f:
        return f.read()


# (이름, SVG를 만드는 함수, 출력에 반드시 나타나야 할 문구)
SVG_CASES = [
    ("팔레트 밖 색상", lambda: MINIMAL.replace("#D97757", "#FF0000"), "승인 팔레트 외 색상"),
    (
        "viewBox 누락 + width/height 하드코딩",
        lambda: MINIMAL.replace('viewBox="0 0 120 120"', 'width="120" height="120"'),
        "viewBox 누락",
    ),
    ("접근성 레이블 누락", lambda: MINIMAL.replace(' aria-label="t"', ""), "aria-label 누락"),
    (
        "외부 리소스 참조",
        lambda: MINIMAL.replace(
            '<circle cx="60" cy="60" r="30" fill="#D97757"/>',
            '<image href="https://example.com/x.png"/>',
        ),
        "외부 리소스 참조",
    ),
    ("mask 밖 #000000", lambda: MINIMAL.replace("#D97757", "#000000"), "<mask> 내부에서만"),
    (
        "xmlns 누락",
        lambda: MINIMAL.replace(' xmlns="http://www.w3.org/2000/svg"', ""),
        "xmlns 선언 누락",
    ),
    # color 속성은 부모의 상속값을 이긴다. 이게 붙으면 아이콘 세트 안에서 테마를 못 따라간다.
    (
        "currentColor + 루트 color 속성 (상속 차단)",
        lambda: MINIMAL.replace("<svg ", '<svg color="#3D2B24" ').replace(
            'fill="#D97757"', 'fill="currentColor"'
        ),
        "CSS 상속을 이긴다",
    ),
    # 실제 시안에서 뿔 좌표 한 점만 1단위 틀어 놓는다. 나머지는 전부 규격과 일치하므로
    # 규격 이탈 검사가 실제로 좌표를 보고 있다는 것이 증명된다.
    (
        "공통 조형 규격 이탈 (뿔 1단위)",
        lambda: real_a1().replace("C22 30 30 38 41 42 Z", "C22 30 30 38 41 43 Z"),
        "공통 조형 규격 이탈",
    ),
]


def run(args):
    p = subprocess.run(
        ["node", "build.js"] + args,
        cwd=ROOT,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    return p.returncode, (p.stdout or "") + (p.stderr or "")


def main():
    if os.path.exists(MUTANT):
        os.remove(MUTANT)

    code, out = run(["--check"])
    if code != 0:
        print("기준선이 이미 실패한다 — 결함 주입 전에 이것부터 고칠 것\n")
        print(out)
        return 1

    failures = []

    # ── SVG 검사 ──
    try:
        for name, make, expect in SVG_CASES:
            with open(MUTANT, "w", encoding="utf-8") as f:
                f.write(make())
            code, out = run(["--check"])
            if code == 0:
                failures.append(f"{name}: 검사기가 통과시켰다 (잡아야 함)")
                print(f"  X {name} — 미검출")
            elif expect not in out:
                failures.append(f'{name}: 실패하긴 했으나 "{expect}" 사유가 없다')
                print(f"  X {name} — 다른 사유로 실패")
            else:
                print(f"  O {name}")
    finally:
        if os.path.exists(MUTANT):
            os.remove(MUTANT)

    # ── ICO 검사 ── 생성물을 직접 손상시켜 --verify-ico가 잡는지 본다
    target = os.path.join(ICO_DIR, "A1-face.ico")
    if not os.path.exists(target):
        print("  - ICO 검사 건너뜀 (ico/ 미생성 — 먼저 `node build.js` 실행)")
    else:
        backup = target + ".bak"
        shutil.copy2(target, backup)
        try:
            code, out = run(["--verify-ico"])
            if code != 0:
                failures.append("ICO 기준선이 이미 실패한다")
                print("  X ICO 기준선 — 손상 전에 이미 실패")
            else:
                # 마지막 프레임을 잘라낸다. 파일은 여전히 열리지만 프레임이 빈다.
                with open(target, "rb") as f:
                    data = f.read()
                with open(target, "wb") as f:
                    f.write(data[: len(data) // 2])
                code, out = run(["--verify-ico"])
                if code == 0:
                    failures.append("ICO 잘림: 검사기가 통과시켰다")
                    print("  X ICO 잘림 — 미검출")
                elif "프레임" not in out:
                    failures.append("ICO 잘림: 실패했으나 프레임 사유가 아니다")
                    print("  X ICO 잘림 — 다른 사유로 실패")
                else:
                    print("  O ICO 프레임 잘림")
        finally:
            shutil.move(backup, target)

    # ── 정리 확인 ──
    code, out = run(["--check"])
    if code != 0:
        print("\n뮤턴트 제거 후에도 실패한다 — 정리가 덜 됐다")
        print(out)
        return 1
    code, _ = run(["--verify-ico"])
    if os.path.exists(target) and code != 0:
        print("\nICO 복원이 덜 됐다")
        return 1

    total = len(SVG_CASES) + (1 if os.path.exists(target) else 0)
    print()
    if failures:
        print(f"검출 실패 {len(failures)}건")
        for f in failures:
            print("  -", f)
        return 1
    print(f"결함 {total}종 전건 검출 · 제거 후 기준선 복귀 확인")
    return 0


if __name__ == "__main__":
    sys.exit(main())
