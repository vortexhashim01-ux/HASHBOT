"""Tool registry with argument-dependent risk levels.

Risk is a first-class part of the registry: it decides whether a call runs
immediately or is frozen into an approval card. HIGH tools additionally expose
a ``prepare`` function that resolves all ambiguity *before* the card is shown,
so the person approving sees exactly what will happen and the exact arguments
are frozen.
"""

from __future__ import annotations

import json
from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import TimeoutError as FutureTimeout
from dataclasses import dataclass
from typing import Any, Callable, Literal

from hashbot.core.models import ToolResult
from hashbot.core.secrets import scrub
from hashbot.tools.errors import ToolError

Risk = Literal["READ", "LOW", "HIGH"]
RISK_ORDER: dict[str, int] = {"READ": 0, "LOW": 1, "HIGH": 2}


@dataclass(frozen=True)
class PreparedAction:
    """The frozen result of resolving a HIGH-risk call."""

    preview: str
    arguments: dict[str, Any]


ToolFunc = Callable[[dict[str, Any]], ToolResult]
PrepareFunc = Callable[[dict[str, Any]], PreparedAction]
RiskFunc = Callable[[dict[str, Any]], Risk]


@dataclass(frozen=True)
class ToolSpec:
    name: str
    description: str
    input_schema: dict[str, Any]
    func: ToolFunc
    risk: Risk | RiskFunc
    service: str
    prepare: PrepareFunc | None = None
    read_only: bool = False


def default_preview(arguments: dict[str, Any]) -> str:
    return json.dumps(arguments, indent=2, ensure_ascii=False, default=str)


class ToolRegistry:
    def __init__(self) -> None:
        self._tools: dict[str, ToolSpec] = {}

    def register(self, spec: ToolSpec) -> None:
        if spec.name in self._tools:
            raise ValueError(f"Tool '{spec.name}' is already registered")
        self._tools[spec.name] = spec

    def register_all(self, specs: list[ToolSpec]) -> None:
        for spec in specs:
            self.register(spec)

    def get(self, name: str) -> ToolSpec | None:
        return self._tools.get(name)

    def names(self) -> list[str]:
        return sorted(self._tools)

    def specs(self) -> list[dict[str, Any]]:
        """The neutral tool shape both LLM clients translate for their provider."""
        return [
            {
                "name": spec.name,
                "description": spec.description,
                "input_schema": spec.input_schema,
            }
            for spec in self._tools.values()
        ]

    def risk_for(self, name: str, arguments: dict[str, Any]) -> Risk:
        spec = self.get(name)
        if spec is None:
            return "HIGH"  # unknown tools are never trusted
        if callable(spec.risk):
            return spec.risk(arguments)
        return spec.risk

    # ----------------------------------------------------------------- runtime
    def run(self, name: str, arguments: dict[str, Any], *, timeout_seconds: float = 45.0) -> ToolResult:
        spec = self.get(name)
        if spec is None:
            return ToolResult.failure(f"There is no tool named '{name}'.")
        return run_with_timeout(spec.func, arguments, timeout_seconds=timeout_seconds)


def run_with_timeout(
    func: ToolFunc, arguments: dict[str, Any], *, timeout_seconds: float = 45.0
) -> ToolResult:
    """Run a tool in a worker thread so one hung API call cannot freeze the app."""
    executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="hashbot-tool")
    future = executor.submit(func, arguments)
    try:
        return future.result(timeout=timeout_seconds)
    except FutureTimeout:
        return ToolResult.failure(
            f"The tool took longer than {int(timeout_seconds)} seconds and was abandoned. "
            "Check your connection and try again."
        )
    except ToolError as exc:
        return ToolResult.failure(exc.message)
    except Exception as exc:  # noqa: BLE001 - never show a raw traceback to the user
        return ToolResult.failure(
            f"The tool failed: {scrub(str(exc)) or exc.__class__.__name__}"
        )
    finally:
        executor.shutdown(wait=False, cancel_futures=True)
