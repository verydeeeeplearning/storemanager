"""모델 게이트웨이 우회 센서 (PLAN_70 Phase 4.13, 진단 D-53).

## 무엇을 지키는가

`src` 안에서 모델을 만드는 길은 `ModelGatewayPort` 뒤에 있는 전송 계층 몇 곳뿐이다. 그 밖의
곳이 모델을 직접 만들면 privacy 판정, 예산, 감사를 지나지 않는 경로가 생긴다.

## 이름 검색으로 안 잡히는 우회

`init_chat_model`이라는 글자를 찾는 센서는 두 가지를 놓친다.

1. `create_agent`, `create_deep_agent`는 `model=`에 문자열을 받으면 내부에서 `init_chat_model`을
   부른다. `create_deep_agent(model=None)`이면 기본 모델 `ChatAnthropic`을 만든다.
2. provider 클래스(`ChatOpenAI`, `OpenAI` 등)를 직접 만들거나 provider SDK를 import하는 길이다.

그래서 이 센서는 AST로 다음을 본다. 주석과 문자열 속 언급은 무시한다.

| 규칙 | 대상 |
|---|---|
| `import:<모듈>` | provider 패키지 import(함수 안 지연 import 포함) |
| `call:<이름>` | `init_chat_model`, `init_embeddings`, provider 클래스 직접 생성 |
| `agent_factory_model:<이름>` | `create_agent` 계열 호출의 `model`이 없거나 `None`이거나 문자열 |
| `subagent_spec_string_model` | 하위 에이전트 spec dict의 `"model"`이 문자열인 경우 |

## 허용 목록

허용 목록은 파일 단위로 좁힌다. `src/infrastructure/model/` 전체를 허용하지 않아 새 파일이
조용히 허용되지 않는다. 항목마다 이유와, 그 전송 계층을 게이트웨이 뒤에 꽂는 조립 함수를
적고, 조립 함수가 실제로 composition root에서 참조되는지 확인한다. 허용 항목이 더는 일치하지
않으면 낡은 항목이므로 실패시켜 삭제를 강제한다.

## 처음부터 초록인 센서

HEAD에서 위반이 0건이어서 이 센서는 처음부터 통과한다. 그래서 합성 소스에 대한 양성 대조,
실제 파일에 위반을 주입한 변이, 허용 목록을 비웠을 때 실제 트리에서 위반이 잡히는지가
RED의 역할을 한다. 서명 타입(`model: str | BaseChatModel`)을 좁히는 일은 하위 에이전트 조립
항목(4.12)의 범위라 여기서 하지 않는다.
"""

from __future__ import annotations

import ast
import re
import sys
from dataclasses import dataclass
from functools import cache
from pathlib import Path
from typing import Final

import pytest

_REPO_ROOT = Path(__file__).resolve().parents[2]
_SRC = _REPO_ROOT / "src"
_COMPOSITION = _SRC / "infrastructure" / "composition"

_PROVIDER_MODULES: Final = (
    "langchain_openai",
    "langchain_deepseek",
    "langchain_anthropic",
    "langchain_google_genai",
    "langchain_google_vertexai",
    "langchain_ollama",
    "langchain_community",
    "langchain_aws",
    "langchain_groq",
    "langchain_mistralai",
    "langchain_cohere",
    "langchain_huggingface",
    "langchain_xai",
    "langchain_fireworks",
    "langchain_together",
    "langchain_litellm",
    "openai",
    "anthropic",
    "litellm",
    "google.genai",
    "google.generativeai",
    "vertexai",
    "ollama",
    "cohere",
    "mistralai",
    "groq",
)
"""provider 전송 패키지. `langchain_core`와 `langchain_tavily`는 모델 provider가 아니다."""

_MODEL_FACTORIES: Final = frozenset({"init_chat_model", "init_embeddings"})
_PROVIDER_CLASS = re.compile(
    r"^(Async)?(Azure)?"
    r"(Chat(OpenAI|DeepSeek|Anthropic|Google\w*|Vertex\w*|Ollama|LiteLLM|Mistral\w*|Groq|Bedrock\w*"
    r"|XAI|Fireworks|Together|Cohere|HuggingFace\w*)"
    r"|OpenAI|Anthropic|OpenAIEmbeddings)$"
)
_AGENT_FACTORIES: Final = frozenset(
    {"create_agent", "create_deep_agent", "assemble_deep_agent", "create_react_agent"}
)


@dataclass(frozen=True)
class Finding:
    path: str
    rule: str
    line: int


def _terminal_name(func: ast.expr) -> str:
    if isinstance(func, ast.Name):
        return func.id
    if isinstance(func, ast.Attribute):
        return func.attr
    return ""


def _is_unsafe_model_value(value: ast.expr) -> bool:
    """문자열 상수, f-string, `None` 상수는 게이트웨이를 거치지 않는 모델 지정이다."""
    if isinstance(value, ast.JoinedStr):
        return True
    return isinstance(value, ast.Constant) and (value.value is None or isinstance(value.value, str))


class _Scanner(ast.NodeVisitor):
    def __init__(self, path: str) -> None:
        self.path = path
        self.found: set[Finding] = set()

    def _add(self, rule: str, node: ast.AST) -> None:
        self.found.add(Finding(self.path, rule, getattr(node, "lineno", 0)))

    def _import(self, dotted: str, node: ast.AST) -> None:
        for prefix in _PROVIDER_MODULES:
            if dotted == prefix or dotted.startswith(prefix + "."):
                self._add(f"import:{prefix}", node)
                return

    def visit_Import(self, node: ast.Import) -> None:
        for alias in node.names:
            self._import(alias.name, node)
        self.generic_visit(node)

    def visit_ImportFrom(self, node: ast.ImportFrom) -> None:
        module = node.module or ""
        self._import(module, node)
        for alias in node.names:
            self._import(f"{module}.{alias.name}", node)
            if alias.name in _MODEL_FACTORIES:
                self._add(f"call:{alias.name}", node)
        self.generic_visit(node)

    def visit_Call(self, node: ast.Call) -> None:
        name = _terminal_name(node.func)
        if name in _MODEL_FACTORIES or _PROVIDER_CLASS.match(name):
            self._add(f"call:{name}", node)
        elif name in _AGENT_FACTORIES:
            self._check_agent_factory(name, node)
        elif name == "SubAgent":
            for keyword in node.keywords:
                if keyword.arg == "model" and _is_unsafe_model_value(keyword.value):
                    self._add("subagent_spec_string_model", node)
        self.generic_visit(node)

    def _check_agent_factory(self, name: str, node: ast.Call) -> None:
        rule = f"agent_factory_model:{name}"
        model: ast.expr | None = None
        for keyword in node.keywords:
            if keyword.arg is None:
                self._add(rule, node)  # `**kwargs`로는 model을 확인할 수 없다.
                return
            if keyword.arg == "model":
                model = keyword.value
        if model is None and node.args:
            model = node.args[0]
        if model is None or _is_unsafe_model_value(model):
            self._add(rule, node)

    def visit_Dict(self, node: ast.Dict) -> None:
        keys = {
            key.value: value
            for key, value in zip(node.keys, node.values, strict=True)
            if isinstance(key, ast.Constant) and isinstance(key.value, str)
        }
        model = keys.get("model")
        if (
            {"name", "system_prompt"} <= set(keys)
            and model is not None
            and _is_unsafe_model_value(model)
        ):
            self._add("subagent_spec_string_model", node)
        self.generic_visit(node)


def scan_source(source: str, path: str) -> set[Finding]:
    scanner = _Scanner(path)
    scanner.visit(ast.parse(source, filename=path))
    return scanner.found


def _relative(path: Path) -> str:
    return path.relative_to(_REPO_ROOT).as_posix()


def _source_files() -> list[Path]:
    # 추적 전 새 파일도 잡아야 하므로 git ls-files가 아니라 rglob를 쓴다.
    return sorted(p for p in _SRC.rglob("*.py") if "__pycache__" not in p.parts)


@cache
def scan_tree() -> frozenset[Finding]:
    found: set[Finding] = set()
    for path in _source_files():
        found |= scan_source(path.read_text(encoding="utf-8"), _relative(path))
    return frozenset(found)


@dataclass(frozen=True)
class Allowed:
    reason: str
    wired_by: str
    """이 전송 계층을 게이트웨이 뒤에 꽂는 조립 함수. composition root에서 참조돼야 한다."""


_ALLOWED: Final[dict[tuple[str, str], Allowed]] = {
    ("src/infrastructure/model/deepseek_provider.py", "import:langchain_deepseek"): Allowed(
        "DeepSeek 전송 계층이다. 지연 생성한 클라이언트를 게이트웨이 provider로 감싼다.",
        "make_deepseek_provider",
    ),
    ("src/infrastructure/model/deepseek_provider.py", "call:ChatDeepSeek"): Allowed(
        "위와 같다. 호출 시점의 privacy 판정, 예산, 감사는 게이트웨이가 한다.",
        "make_deepseek_provider",
    ),
    ("src/infrastructure/model/deepseek_provider.py", "import:openai"): Allowed(
        "ChatDeepSeek가 사용하는 SDK의 공개 예외 타입만 분류한다. "
        "OpenAI 클라이언트 생성은 허용하지 않으며 아래 별도 센서로 import 이름을 제한한다.",
        "make_deepseek_provider",
    ),
    ("src/infrastructure/model/openai_provider.py", "import:openai"): Allowed(
        "vision 전송 계층이다. 게이트웨이의 provider로만 들어간다.",
        "make_openai_vision_provider",
    ),
    ("src/infrastructure/model/openai_provider.py", "call:OpenAI"): Allowed(
        "위와 같다.",
        "make_openai_vision_provider",
    ),
    ("src/infrastructure/okf/embedding.py", "import:openai"): Allowed(
        "임베딩 전송 계층이다. 게이트웨이의 embedding_provider로만 들어간다.",
        "make_openai_embedder",
    ),
    ("src/infrastructure/okf/embedding.py", "call:OpenAI"): Allowed(
        "위와 같다.",
        "make_openai_embedder",
    ),
    ("src/infrastructure/model/decision_provider.py", "import:openai"): Allowed(
        "Decisions API 전송 계층이다. DecisionModelGateway 의 provider 로만 들어가며, 호출 전 "
        "privacy 판정, 비식별화, 예산 입장은 게이트웨이가 끝낸다. 예외 타입 분류에도 쓴다.",
        "make_openai_decision_provider",
    ),
    ("src/infrastructure/model/decision_provider.py", "call:OpenAI"): Allowed(
        "위와 같다. 클라이언트는 SDK 재시도를 끈 채 지연 생성한다.",
        "make_openai_decision_provider",
    ),
    ("src/infrastructure/model/resilient_provider.py", "import:openai"): Allowed(
        "재시도 대상 예외 타입을 분류하기 위해 import만 한다. 클라이언트를 만들지 않는다.",
        "make_resilient_provider",
    ),
}


def _violations(allowed: dict[tuple[str, str], Allowed]) -> set[Finding]:
    return {f for f in scan_tree() if (f.path, f.rule) not in allowed}


def test_the_scan_is_not_vacuous() -> None:
    """양성 대조. 스캔이 실제 파일을 읽는지 확인한다(0건 스캔의 초록은 무의미하다)."""
    assert len(_source_files()) > 500, "src 파이썬 파일을 500개도 못 찾았다. 경로가 바뀌었다."
    # 허용 목록을 비운 상태에서는 실제 전송 계층이 잡혀야 한다.
    unallowed = _violations({})
    assert Finding("src/infrastructure/model/deepseek_provider.py", "call:ChatDeepSeek", 0) in {
        Finding(f.path, f.rule, 0) for f in unallowed
    }


def test_src_creates_no_model_outside_the_gateway_transports() -> None:
    """본문. 허용 목록 밖에서 모델을 만들거나 provider SDK를 import하지 않는다."""
    violations = sorted(_violations(_ALLOWED), key=lambda f: (f.path, f.line, f.rule))
    assert not violations, (
        "게이트웨이를 거치지 않고 모델을 만드는 코드가 있다:\n"
        + "\n".join(f"  {f.path}:{f.line} {f.rule}" for f in violations)
        + "\n모델 호출은 ModelGatewayPort 뒤의 전송 계층에서만 만든다. 정말 새 전송 계층이면 "
        "조립 함수와 이유를 적어 `_ALLOWED`에 올린다."
    )


def test_deepseek_sdk_import_only_exposes_public_exception_types() -> None:
    path = "src/infrastructure/model/deepseek_provider.py"
    tree = ast.parse((_REPO_ROOT / path).read_text(encoding="utf-8"))
    imports = [
        node
        for node in ast.walk(tree)
        if isinstance(node, ast.ImportFrom)
        and node.module
        and (node.module == "openai" or node.module.startswith("openai."))
    ]
    assert imports
    assert all(
        node.module == "openai"
        and {alias.name for alias in node.names} <= {"APIConnectionError", "APIStatusError"}
        for node in imports
    )
    assert not any(
        isinstance(node, ast.Import)
        and any(alias.name == "openai" or alias.name.startswith("openai.") for alias in node.names)
        for node in ast.walk(tree)
    )
    assert (path, "call:OpenAI") not in _ALLOWED
    assert Finding(path, "call:OpenAI", 0) in {
        Finding(finding.path, finding.rule, 0)
        for finding in scan_source("from openai import OpenAI\nOpenAI()", path)
        if (finding.path, finding.rule) not in _ALLOWED
    }


def test_every_allowed_entry_still_matches_something() -> None:
    """낡은 허용 항목은 지키는 척만 한다. 더는 일치하지 않으면 삭제를 강제한다."""
    actual = {(f.path, f.rule) for f in scan_tree()}
    stale = sorted(set(_ALLOWED) - actual)
    assert not stale, f"더는 일치하지 않는 허용 항목: {stale}. 지운다."


def test_every_allowed_transport_is_wired_behind_the_gateway_by_the_composition_root() -> None:
    composition = "\n".join(
        p.read_text(encoding="utf-8")
        for p in sorted(_COMPOSITION.rglob("*.py"))
        if "__pycache__" not in p.parts
    )
    assert composition, "composition root를 읽지 못했다"
    for (path, rule), allowed in _ALLOWED.items():
        assert allowed.reason.strip(), f"{path} {rule}: 이유가 비어 있다"
        assert allowed.wired_by in composition, (
            f"{path} {rule}: 조립 함수 `{allowed.wired_by}`를 composition root가 참조하지 않는다. "
            "게이트웨이 뒤에 꽂히지 않은 전송 계층이면 허용할 수 없다."
        )


def test_allowed_files_exist_and_are_individual_files() -> None:
    """디렉터리 단위 허용은 새 파일을 조용히 허용한다. 파일 단위로만 둔다."""
    for path, _rule in _ALLOWED:
        assert path.endswith(".py"), f"디렉터리 단위 허용: {path}"
        assert (_REPO_ROOT / path).is_file(), f"허용 항목의 파일이 없다: {path}"


_BYPASS_SOURCES: Final = {
    "init_chat_model 호출": (
        "from langchain.chat_models import init_chat_model\ninit_chat_model('openai:gpt-4o')\n",
        "call:init_chat_model",
    ),
    "속성으로 부른 init_chat_model": (
        "import langchain.chat_models as cm\ncm.init_chat_model('x')\n",
        "call:init_chat_model",
    ),
    "provider 패키지 import": (
        "from langchain_openai import ChatOpenAI\n",
        "import:langchain_openai",
    ),
    "함수 안 지연 import": (
        "def f():\n    import anthropic\n",
        "import:anthropic",
    ),
    "openai SDK import": ("from openai import OpenAI\n", "import:openai"),
    "google genai import": ("from google import genai\n", "import:google.genai"),
    "provider 클래스 생성": ("m = ChatAnthropic(model='x')\n", "call:ChatAnthropic"),
    "속성으로 만든 provider 클래스": (
        "import openai\nc = openai.AsyncOpenAI()\n",
        "call:AsyncOpenAI",
    ),
    "create_deep_agent 문자열 model": (
        "create_deep_agent(model='anthropic:claude', tools=[])\n",
        "agent_factory_model:create_deep_agent",
    ),
    "create_deep_agent model 없음(기본 모델)": (
        "create_deep_agent(tools=[])\n",
        "agent_factory_model:create_deep_agent",
    ),
    "create_agent model=None": (
        "create_agent(model=None, tools=[])\n",
        "agent_factory_model:create_agent",
    ),
    "create_agent 위치 인자 문자열": (
        "create_agent('openai:gpt-4o', tools=[])\n",
        "agent_factory_model:create_agent",
    ),
    "create_agent f-string": (
        "create_agent(model=f'openai:{name}')\n",
        "agent_factory_model:create_agent",
    ),
    "assemble_deep_agent 문자열": (
        "assemble_deep_agent(model='x:y', tools=[])\n",
        "agent_factory_model:assemble_deep_agent",
    ),
    "kwargs 펼침은 확인할 수 없음": (
        "create_deep_agent(**options)\n",
        "agent_factory_model:create_deep_agent",
    ),
    "하위 에이전트 spec dict의 문자열 model": (
        "spec = {'name': 'a', 'description': 'd', 'system_prompt': 'p', 'model': 'x:y'}\n",
        "subagent_spec_string_model",
    ),
    "SubAgent 호출의 문자열 model": (
        "SubAgent(name='a', model='x:y')\n",
        "subagent_spec_string_model",
    ),
}

_CLEAN_SOURCES: Final = {
    "게이트웨이 모델 변수": "create_agent(model=model, tools=[])\n",
    "속성 값 모델": "create_deep_agent(model=self.model, tools=[])\n",
    "langchain_core import": "from langchain_core.messages import AIMessage\n",
    "langchain_core 결과 클래스": "r = ChatResult(generations=[ChatGeneration(message=m)])\n",
    "tavily import": "from langchain_tavily import TavilySearch\n",
    "주석과 문자열 속 이름": "# init_chat_model('x')\ns = \"ChatOpenAI(model='x')\"\n",
    "모델이 변수인 spec dict": "spec = {'name': 'a', 'system_prompt': 'p', 'model': model}\n",
    "name 없는 일반 dict": "m = {'model': 'model_name'}\n",
    "함수 정의는 호출이 아니다": "def create_agent(model='x'):\n    pass\n",
}


def test_the_scanner_catches_every_known_bypass_shape() -> None:
    """합성 소스 양성 대조. 이 목록의 각 모양을 규칙 하나씩 반드시 잡는다."""
    missed: list[str] = []
    for label, (source, rule) in _BYPASS_SOURCES.items():
        if rule not in {f.rule for f in scan_source(source, "src/x.py")}:
            missed.append(f"{label} -> {rule}")
    assert not missed, f"스캐너가 놓친 우회 모양: {missed}"


def test_the_scanner_does_not_flag_clean_code() -> None:
    """합성 소스 음성 대조. 정상 코드를 위반으로 읽으면 센서가 소음이 된다."""
    flagged = {
        label: sorted(f.rule for f in scan_source(source, "src/x.py"))
        for label, source in _CLEAN_SOURCES.items()
        if scan_source(source, "src/x.py")
    }
    assert not flagged, f"정상 코드를 위반으로 읽었다: {flagged}"


def test_a_bypass_injected_into_a_real_source_file_is_caught() -> None:
    """변이. 실제 파일 내용에 우회 한 줄을 붙이면 허용 목록을 지나서도 잡힌다."""
    target = _SRC / "infrastructure" / "agents" / "apps.py"
    source = target.read_text(encoding="utf-8")
    assert not {
        f for f in scan_source(source, _relative(target)) if (f.path, f.rule) not in _ALLOWED
    }

    mutated = (
        source + "\nfrom langchain.chat_models import init_chat_model\n_m = init_chat_model('x')\n"
    )
    caught = {f.rule for f in scan_source(mutated, _relative(target))}
    assert "call:init_chat_model" in caught

    mutated = source + "\n_g = create_deep_agent(model='anthropic:claude', tools=[])\n"
    assert "agent_factory_model:create_deep_agent" in {
        f.rule for f in scan_source(mutated, _relative(target))
    }


def test_a_new_untracked_file_with_a_bypass_is_reported(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """추적 전 새 파일도 잡는다. git ls-files가 아니라 rglob로 스캔하기 때문이다."""
    module = tmp_path / "src" / "infrastructure" / "newpkg" / "sneaky.py"
    module.parent.mkdir(parents=True)
    module.write_text(
        "from langchain.chat_models import init_chat_model\n"
        "def build():\n    return init_chat_model('openai:gpt-4o')\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(sys.modules[__name__], "_REPO_ROOT", tmp_path)
    monkeypatch.setattr(sys.modules[__name__], "_SRC", tmp_path / "src")
    scan_tree.cache_clear()
    try:
        found = {(f.path, f.rule) for f in scan_tree()}
    finally:
        scan_tree.cache_clear()
    assert ("src/infrastructure/newpkg/sneaky.py", "call:init_chat_model") in found
