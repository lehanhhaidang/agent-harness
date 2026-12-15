"""`ask_user`: the model asks the person chatting to confirm, choose, or fill a short form (spec P4-01, item 1).

The call waits for the answer: `asks` turns the arguments into a question, the run pauses, and once the person
answered the call runs again and returns the answer to the model. A form written by the model can never contain
secret fields.
"""

import json
from collections.abc import Mapping
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from domain.inputs.forms import (
    MAX_FIELDS,
    MAX_MESSAGE,
    MAX_OPTIONS,
    InputProblemError,
    check_message,
    check_options,
    check_schema,
)
from enums.approvals import InputAsker, InputKind
from enums.tools import ToolErrorCode
from providers.tool.base import NativeToolPlugin, ToolArguments, parse_arguments, schema_of
from services.chat.contracts import InputAsk, InputOption, ToolOutcome
from services.tools.contracts import ToolHints, ToolInvocation, ToolPluginManifest, ToolSpec

NOT_IN_A_CHAT = ToolOutcome.error(
    ToolErrorCode.INVALID_INPUT_REQUEST, "Questions can only be asked in a chat, where someone can answer."
)


class AskOption(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    id: str = Field(description="Returned in the answer when chosen.")
    label: str = Field(description="What the person reads.")


class QuestionKind(StrEnum):
    CONFIRM = InputKind.CONFIRM.value
    CHOOSE = InputKind.CHOOSE.value
    FORM = InputKind.FORM.value


class AskUserArgs(ToolArguments):
    kind: QuestionKind = Field(description="confirm: a yes/no question. choose: pick from options. form: fill fields.")
    message: str = Field(max_length=MAX_MESSAGE, description="The question, in the user's language.")
    options: list[AskOption] = Field(
        default_factory=list, max_length=MAX_OPTIONS, description="For choose: 2 to 10 options."
    )
    multiple: bool = Field(default=False, description="For choose: whether several options may be picked.")
    fields: dict[str, dict[str, Any]] = Field(
        default_factory=dict,
        description=f"For form: up to {MAX_FIELDS} fields by name, each a JSON Schema of type string (optional "
        "minLength, maxLength, format email/uri/date/date-time, enum), number, integer (minimum, maximum), boolean, "
        "or array of string enum (several choices); each may have a title and description. Never ask for "
        "passwords, keys, or other secrets.",
    )
    required: list[str] = Field(default_factory=list, description="For form: the names of fields that must be filled.")


MANIFEST = ToolPluginManifest(
    name="ask",
    label="Ask the user",
    description="Lets the model ask the person chatting to confirm, choose, or fill a short form.",
    credential_schema=(),
    tools=(
        ToolSpec(
            name="ask_user",
            label="Ask the user",
            description="Asks the person chatting a question with buttons or a short form, and waits for the answer.",
            model_description="Ask the person you are talking to a question when you need their decision or "
            "details to go on: a yes/no confirmation, a choice between options, or a short form. The result is "
            'their answer: {"action": "accept", "content": ...}, or "decline" when they say no, or "cancel" when '
            "they dismiss it. Ask only what you need; never ask for passwords, API keys, or other secrets.",
            parameters=schema_of(AskUserArgs),
            hints=ToolHints(read_only=True),
        ),
    ),
)


class AskToolPlugin(NativeToolPlugin):
    def __init__(self) -> None:
        super().__init__(MANIFEST, {"ask_user": self._answered}, {"ask_user": self._question})

    def _question(self, invocation: ToolInvocation) -> InputAsk | ToolOutcome | None:
        """The question to ask, once; None after the person answered."""
        if invocation.call.answer is not None:
            return None
        args = parse_arguments(AskUserArgs, invocation.call.arguments)
        if isinstance(args, ToolOutcome):
            return ToolOutcome.error(ToolErrorCode.INVALID_INPUT_REQUEST, args.text)
        try:
            return question_of(args)
        except InputProblemError as problem:
            return ToolOutcome.error(ToolErrorCode.INVALID_INPUT_REQUEST, f"This question cannot be asked: {problem}.")

    def _answered(self, invocation: ToolInvocation) -> ToolOutcome:
        answer = invocation.call.answer
        if answer is None:
            return NOT_IN_A_CHAT
        return ToolOutcome.ok(json.dumps(answer.for_model(), ensure_ascii=False))


def question_of(args: AskUserArgs) -> InputAsk:
    """Raises `InputProblemError` for a question that cannot be asked."""
    check_message(args.message)
    kind = InputKind(args.kind.value)
    if kind is InputKind.CHOOSE:
        check_options([(o.id, o.label) for o in args.options])
        options = tuple(InputOption(o.id, o.label.strip()) for o in args.options)
        return InputAsk(kind, args.message, InputAsker.MODEL, options=options, multiple=args.multiple)
    if kind is InputKind.FORM:
        schema: Mapping[str, Any] = {"type": "object", "properties": args.fields, "required": args.required}
        check_schema(schema, secrets_allowed=False)
        return InputAsk(kind, args.message, InputAsker.MODEL, schema=schema)
    return InputAsk(kind, args.message, InputAsker.MODEL)
