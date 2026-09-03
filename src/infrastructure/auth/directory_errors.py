"""인증 디렉터리 쓰기 실패 — 공급자와 무관한 계약 오류 (PLAN_63 Phase B).

🔴 **왜 별도 모듈인가.** 이 예외는 `supabase_directory.py` 가 정의하고 있었는데, PLAN_63
Phase E 가 그 파일을 **지운다.** 새 어댑터가 거기서 import 하면 삭제 당일에 import 가 끊기고,
그 실패는 "가입이 안 된다" 로만 보인다. 공급자보다 오래 사는 것은 공급자 파일에 두지 않는다.
"""

from __future__ import annotations


class AuthDirectoryUnavailable(RuntimeError):
    """디렉터리에 소속을 적지 못했다. 🔒 호출자는 **트랜잭션을 되돌려야** 한다.

    조용히 성공으로 넘기면 테넌트는 만들어졌는데 토큰은 영원히 그것을 모르는 계정이 남고,
    사용자에게는 401 로만 보인다.
    """
