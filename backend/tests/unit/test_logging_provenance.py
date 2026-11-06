"""Where a logged ``user_id_hash`` may come from — REQ-OBS-003, ADR 0011 (S4-D6,
C3, C4).

The one sanctioned path is ``record_user_id_hash(<hasher>.user_id(<verified
user UUID>))``. A source scan of ``app/`` holds every later change to it: no
hand-made HMAC, no other way to set the field or pass it to a log line, and no
production module importing test code. Each rule is also run against small
counter-examples, so a scan that finds nothing is known to be looking.
"""

from __future__ import annotations

import ast
from collections.abc import Callable, Iterator
from pathlib import Path

import pytest

APP_ROOT = Path(__file__).resolve().parents[2] / "app"

# The only module that may build an HMAC of an identifier; ``hmac.compare_digest`` is
# allowed anywhere. ``media/signing.py`` also builds one, for CDN URL tokens (ADR 0016,
# §21): it signs a media path and an expiry, never a user identifier, and logs nothing.
_HMAC_OWNER = "core/identifiers.py"
_HMAC_OTHER_OWNERS = frozenset({"media/signing.py"})
_HMAC_BUILDERS = frozenset({"new", "digest", "HMAC"})
# The only module that may name the field as a log field.
_FIELD_OWNER = "core/logging.py"
# The only module that may assign the field.
_STATE_OWNER = "core/request_context.py"

Violation = str
Rule = Callable[[str, ast.Module], Iterator[Violation]]


def _hmac_is_built_only_by_the_hasher(module: str, tree: ast.Module) -> Iterator[Violation]:
    if module == _HMAC_OWNER or module in _HMAC_OTHER_OWNERS:
        return
    for node in ast.walk(tree):
        if (
            isinstance(node, ast.Attribute)
            and isinstance(node.value, ast.Name)
            and node.value.id == "hmac"
            and node.attr in _HMAC_BUILDERS
        ):
            yield f"{module}:{node.lineno} builds an HMAC (hmac.{node.attr})"
        if isinstance(node, ast.ImportFrom) and node.module == "hmac":
            for alias in node.names:
                if alias.name in _HMAC_BUILDERS:
                    yield f"{module}:{node.lineno} imports hmac.{alias.name}"


def _only_hasher_output_is_recorded(module: str, tree: ast.Module) -> Iterator[Violation]:
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        func = node.func
        name = func.attr if isinstance(func, ast.Attribute) else getattr(func, "id", None)
        if name != "record_user_id_hash":
            continue
        (argument,) = node.args if len(node.args) == 1 and not node.keywords else (None,)
        if not (
            isinstance(argument, ast.Call)
            and isinstance(argument.func, ast.Attribute)
            and argument.func.attr == "user_id"
        ):
            yield f"{module}:{node.lineno} records something other than <hasher>.user_id(...)"


def _field_is_set_only_by_the_request_state(module: str, tree: ast.Module) -> Iterator[Violation]:
    for node in ast.walk(tree):
        named = isinstance(node, ast.Constant) and node.value == "user_id_hash"
        if named and module != _FIELD_OWNER:
            yield f"{module}:{getattr(node, 'lineno', 0)} names 'user_id_hash' (a log extra or key)"
        if isinstance(node, ast.keyword) and node.arg == "user_id_hash":
            yield f"{module}:{node.value.lineno} passes user_id_hash= as a keyword"
        assigned = (
            isinstance(node, ast.Attribute)
            and node.attr == "user_id_hash"
            and isinstance(node.ctx, ast.Store)
        )
        if assigned and module != _STATE_OWNER:
            yield f"{module}:{getattr(node, 'lineno', 0)} assigns .user_id_hash directly"


def _app_never_imports_tests(module: str, tree: ast.Module) -> Iterator[Violation]:
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names = [alias.name for alias in node.names]
        elif isinstance(node, ast.ImportFrom):
            names = [node.module or ""]
        else:
            continue
        for name in names:
            if name == "tests" or name.startswith("tests."):
                yield f"{module}:{node.lineno} imports {name}"


RULES: dict[str, Rule] = {
    "hmac-built-only-by-the-hasher": _hmac_is_built_only_by_the_hasher,
    "only-hasher-output-is-recorded": _only_hasher_output_is_recorded,
    "field-set-only-by-the-request-state": _field_is_set_only_by_the_request_state,
    "app-never-imports-tests": _app_never_imports_tests,
}


def _app_modules() -> Iterator[tuple[str, ast.Module]]:
    for path in sorted(APP_ROOT.rglob("*.py")):
        module = path.relative_to(APP_ROOT).as_posix()
        yield module, ast.parse(path.read_text(encoding="utf-8"), filename=module)


def test_the_scan_sees_the_whole_app() -> None:
    modules = dict(_app_modules())

    assert {"main.py", _HMAC_OWNER, _FIELD_OWNER, _STATE_OWNER} <= set(modules)


@pytest.mark.parametrize("rule", RULES.values(), ids=RULES)
def test_app_follows_the_rule(rule: Rule) -> None:
    violations = [found for module, tree in _app_modules() for found in rule(module, tree)]

    assert violations == []


# ------------------------------------ each rule catches what it is meant to

_COUNTER_EXAMPLES = {
    "manual-hmac": ("hmac-built-only-by-the-hasher", "import hmac\nhmac.new(k, m, 'sha256')"),
    "hmac-from-import": ("hmac-built-only-by-the-hasher", "from hmac import HMAC"),
    "raw-uuid-recorded": ("only-hasher-output-is-recorded", "record_user_id_hash(str(user.id))"),
    "variable-recorded": ("only-hasher-output-is-recorded", "record_user_id_hash(value)"),
    "hand-hash-recorded": ("only-hasher-output-is-recorded", "rc.record_user_id_hash(sha(u))"),
    "keyword-recorded": ("only-hasher-output-is-recorded", "record_user_id_hash(value=h)"),
    "extra-dict": (
        "field-set-only-by-the-request-state",
        "log.info('e', extra={'user_id_hash': u})",
    ),
    "extra-keyword": (
        "field-set-only-by-the-request-state",
        "log.info('e', extra=dict(user_id_hash=u))",
    ),
    "direct-assign": ("field-set-only-by-the-request-state", "state.user_id_hash = str(user.id)"),
    "import-tests": ("app-never-imports-tests", "import tests.conftest"),
    "from-tests": ("app-never-imports-tests", "from tests.conftest import NO_ENV_FILE"),
}


@pytest.mark.parametrize(("rule", "source"), _COUNTER_EXAMPLES.values(), ids=_COUNTER_EXAMPLES)
def test_the_rule_catches_its_counter_example(rule: str, source: str) -> None:
    assert list(RULES[rule]("services/example.py", ast.parse(source)))


_ALLOWED = {
    "hasher-output": "record_user_id_hash(hasher.user_id(claims.user_id))",
    "compare-digest": "import hmac\nhmac.compare_digest(a, b)",
    "reading-the-field": "value = state.user_id_hash",
    "similar-module": "import testsuite_helpers",
}


@pytest.mark.parametrize("source", _ALLOWED.values(), ids=_ALLOWED)
def test_the_rules_allow_the_sanctioned_forms(source: str) -> None:
    tree = ast.parse(source)

    assert [found for rule in RULES.values() for found in rule("services/example.py", tree)] == []
