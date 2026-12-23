"""Code tool: the model writes Python and runs it in the workspace's sandbox (spec P3-05, items 3-7)."""

from typing import Protocol

from pydantic import Field

from enums.sandbox import SandboxErrorCode
from libs.caller import WorkspaceId
from providers.tool.base import NativeToolPlugin, ToolArguments, parse_arguments, schema_of
from services.chat.contracts import ToolOutcome
from services.sandbox.contracts import RunResult
from services.tools.contracts import ToolContext, ToolInvocation, ToolPluginManifest, ToolSpec

EXPLANATIONS = {
    SandboxErrorCode.TIMEOUT: "The program ran past the time limit and was stopped.",
    SandboxErrorCode.MEMORY: "The program used more memory than allowed and was stopped.",
    SandboxErrorCode.OUTPUT_LIMIT: "The program printed more than allowed and was stopped.",
    SandboxErrorCode.ERROR: "The program failed.",
}


class CodeRunner(Protocol):
    def run(self, workspace_id: WorkspaceId, code: str) -> RunResult: ...

    def model_note(self, workspace_id: WorkspaceId) -> str:
        """What a model must know to write code for the workspace's sandbox; may be empty."""
        ...


class RunCodeArgs(ToolArguments):
    code: str = Field(
        min_length=1,
        description="A complete Python program. Print results, or end with an expression to get its value.",
    )


MANIFEST = ToolPluginManifest(
    name="code",
    label="Code",
    description="Let the model write and run Python in an isolated sandbox. Choose the sandbox under Code sandbox.",
    credential_schema=(),
    tools=(
        ToolSpec(
            name="run_code",
            label="Run code",
            description="Runs a Python program the model writes, isolated from your server.",
            model_description="Run a Python program and get its output. Use it for calculations, data processing, and "
            "checks that need more than simple arithmetic. Every call starts clean: define everything the program "
            "needs in it. There are no files from the conversation, and the network may be missing.",
            parameters=schema_of(RunCodeArgs),
        ),
    ),
)


class CodeToolPlugin(NativeToolPlugin):
    def __init__(self, runner: CodeRunner) -> None:
        super().__init__(MANIFEST, {"run_code": self._run_code})
        self._runner = runner

    def model_description(self, tool: str, context: ToolContext) -> str:
        """The manifest's text and what the workspace's sandbox can run (spec W-run-code-modules)."""
        return f"{super().model_description(tool, context)} {self._runner.model_note(context.workspace_id)}".rstrip()

    def _run_code(self, invocation: ToolInvocation) -> ToolOutcome:
        args = parse_arguments(RunCodeArgs, invocation.call.arguments)
        if isinstance(args, ToolOutcome):
            return args
        result = self._runner.run(invocation.context.workspace_id, args.code)
        if result.error_code is None:
            return ToolOutcome.ok(_shown(result) or "The program finished without output.")
        explanation = EXPLANATIONS.get(result.error_code, "")
        return ToolOutcome.error(result.error_code, "\n\n".join(p for p in (explanation, _shown(result)) if p))


def _shown(result: RunResult) -> str:
    parts = (("stdout", result.stdout), ("stderr", result.stderr), ("result", result.result))
    return "\n\n".join(f"{label}:\n{text.rstrip()}" for label, text in parts if text.strip())
