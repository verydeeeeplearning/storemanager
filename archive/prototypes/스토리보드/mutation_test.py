# verify.js 변이 테스트 — 검사가 공허하지 않은지 확인한다.
# index.html에 결함을 하나씩 주입해 하네스가 실제로 잡아내는지 본다.
#   python mutation_test.py
import os
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
with open(os.path.join(HERE, 'index.html'), encoding='utf-8') as fh:
    SRC = fh.read()
MUT = os.path.join(tempfile.gettempdir(), 'storyboard_mutation.html')
CROSS = chr(0x2717)
ok = True


def run(mutated, label):
    global ok
    with open(MUT, 'w', encoding='utf-8') as fh:
        fh.write(mutated)
    r = subprocess.run(['node', 'verify.js', MUT], cwd=HERE,
                       capture_output=True, text=True, encoding='utf-8')
    hit = [ln.strip() for ln in (r.stdout or '').splitlines() if ln.strip().startswith(CROSS)]
    if r.returncode == 0 or not hit:
        ok = False
    print(f'{label:<14} exit={r.returncode}  {hit[0] if hit else "*** 검출 실패 ***"}')


run(SRC.replace('data-go="G3"', 'data-go=""').replace(",'G3']", ",'']"), '고아 검출')
run(SRC.replace('data-go="C7b"', 'data-go="ZZZ"', 1), '깨진 링크')
run(SRC.replace('data-go="F3c"', 'data-go="E5f"', 1), '역할 경계')
run(SRC.replace("src:'42 §1.2·§1.3·§2 · 32 §1 · 22 §2',", "", 1), '스키마 누락')
run(
    SRC.replace('<div class="h2" style="margin-top:12px">내 소속</div>', '${nonexistentFn()}', 1),
    '렌더 오류',
)

os.remove(MUT)
print()
print('결과:', '전 항목 검출 — 하네스가 실효적임' if ok else '일부 미검출 — 하네스 보강 필요')
sys.exit(0 if ok else 1)
