"""Time tools: current time, time zone conversion, weekday, and timestamps (spec P3-02, item 6).

Time zones are IANA names, read from the `tzdata` package so lookups do not depend on the host.
"""

from collections.abc import Callable
from datetime import UTC, date, datetime
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import Field

from enums.providers import FieldType
from enums.tools import ToolErrorCode
from libs.clock import utcnow
from providers.tool.base import NativeToolPlugin, ToolArguments, parse_arguments, schema_of
from services.chat.contracts import ToolOutcome
from services.providers.contracts import FormField
from services.tools.contracts import ToolHints, ToolInvocation, ToolPluginManifest, ToolSpec

DEFAULT_TIMEZONE = "UTC"
READ_ONLY = ToolHints(read_only=True)

_TIMEZONE_SETTING = FormField(
    name="default_timezone",
    label="Default time zone",
    type=FieldType.TEXT,
    default=DEFAULT_TIMEZONE,
    placeholder="Asia/Ho_Chi_Minh",
    help="IANA time zone used when the model does not name one.",
)


class CurrentTimeArgs(ToolArguments):
    timezone: str | None = Field(default=None, description="IANA time zone, such as Asia/Ho_Chi_Minh.")


class ConvertTimezoneArgs(ToolArguments):
    datetime: str = Field(description="Local date and time in ISO 8601, such as 2026-12-09T14:30.")
    from_timezone: str = Field(description="IANA time zone of `datetime`.")
    to_timezone: str = Field(description="IANA time zone to convert to.")


class WeekdayArgs(ToolArguments):
    date: str = Field(description="A date in ISO 8601, such as 2026-12-09.")


class TimestampToLocalArgs(ToolArguments):
    timestamp: float = Field(description="Unix timestamp in seconds.")
    timezone: str | None = Field(default=None, description="IANA time zone.")


class LocalToTimestampArgs(ToolArguments):
    datetime: str = Field(description="Local date and time in ISO 8601.")
    timezone: str | None = Field(default=None, description="IANA time zone of `datetime`.")


MANIFEST = ToolPluginManifest(
    name="time",
    label="Time",
    description="Current time, time zone conversion, weekdays, and Unix timestamps.",
    credential_schema=(),
    tools=(
        ToolSpec(
            name="current_time",
            label="Current time",
            description="Tells the current date, time, and weekday in a time zone.",
            model_description="Get the current date, time, and weekday. Use it whenever the answer depends on today's "
            "date or the current time.",
            parameters=schema_of(CurrentTimeArgs),
            settings_schema=(_TIMEZONE_SETTING,),
            hints=READ_ONLY,
        ),
        ToolSpec(
            name="convert_timezone",
            label="Convert time zone",
            description="Converts a local date and time from one time zone to another.",
            model_description="Convert a local date and time from one IANA time zone to another.",
            parameters=schema_of(ConvertTimezoneArgs),
            hints=READ_ONLY,
        ),
        ToolSpec(
            name="weekday",
            label="Weekday",
            description="Tells the weekday of a date.",
            model_description="Get the weekday of a date.",
            parameters=schema_of(WeekdayArgs),
            hints=READ_ONLY,
        ),
        ToolSpec(
            name="timestamp_to_local",
            label="Timestamp to local time",
            description="Converts a Unix timestamp to a local date and time.",
            model_description="Convert a Unix timestamp in seconds to a local date and time in an IANA time zone.",
            parameters=schema_of(TimestampToLocalArgs),
            settings_schema=(_TIMEZONE_SETTING,),
            hints=READ_ONLY,
        ),
        ToolSpec(
            name="local_to_timestamp",
            label="Local time to timestamp",
            description="Converts a local date and time to a Unix timestamp.",
            model_description="Convert a local date and time in an IANA time zone to a Unix timestamp in seconds.",
            parameters=schema_of(LocalToTimestampArgs),
            settings_schema=(_TIMEZONE_SETTING,),
            hints=READ_ONLY,
        ),
    ),
)


class _BadValueError(ValueError):
    """An argument the schema accepted but that names no time zone or date."""


class TimeToolPlugin(NativeToolPlugin):
    def __init__(self, clock: Callable[[], datetime] = utcnow) -> None:
        super().__init__(
            MANIFEST,
            {
                "current_time": _guarded(self._current_time),
                "convert_timezone": _guarded(_convert_timezone),
                "weekday": _guarded(_weekday),
                "timestamp_to_local": _guarded(_timestamp_to_local),
                "local_to_timestamp": _guarded(_local_to_timestamp),
            },
        )
        self._clock = clock

    def _current_time(self, invocation: ToolInvocation) -> ToolOutcome:
        args = parse_arguments(CurrentTimeArgs, invocation.call.arguments)
        if isinstance(args, ToolOutcome):
            return args
        zone = _zone(args.timezone or _default_zone(invocation))
        return ToolOutcome.ok(_describe(self._clock().astimezone(zone), zone))


def _convert_timezone(invocation: ToolInvocation) -> ToolOutcome:
    args = parse_arguments(ConvertTimezoneArgs, invocation.call.arguments)
    if isinstance(args, ToolOutcome):
        return args
    source, target = _zone(args.from_timezone), _zone(args.to_timezone)
    local = _naive(args.datetime).replace(tzinfo=source)
    return ToolOutcome.ok(_describe(local.astimezone(target), target))


def _weekday(invocation: ToolInvocation) -> ToolOutcome:
    args = parse_arguments(WeekdayArgs, invocation.call.arguments)
    if isinstance(args, ToolOutcome):
        return args
    try:
        day = date.fromisoformat(args.date)
    except ValueError as error:
        raise _BadValueError(f"Not an ISO 8601 date: {args.date}") from error
    return ToolOutcome.ok(f"{day.isoformat()} is a {day.strftime('%A')}.")


def _timestamp_to_local(invocation: ToolInvocation) -> ToolOutcome:
    args = parse_arguments(TimestampToLocalArgs, invocation.call.arguments)
    if isinstance(args, ToolOutcome):
        return args
    zone = _zone(args.timezone or _default_zone(invocation))
    try:
        moment = datetime.fromtimestamp(args.timestamp, tz=UTC)
    except (OverflowError, OSError, ValueError) as error:
        raise _BadValueError(f"Timestamp out of range: {args.timestamp}") from error
    return ToolOutcome.ok(_describe(moment.astimezone(zone), zone))


def _local_to_timestamp(invocation: ToolInvocation) -> ToolOutcome:
    args = parse_arguments(LocalToTimestampArgs, invocation.call.arguments)
    if isinstance(args, ToolOutcome):
        return args
    zone = _zone(args.timezone or _default_zone(invocation))
    local = _naive(args.datetime).replace(tzinfo=zone)
    return ToolOutcome.ok(f"{int(local.timestamp())} ({local.isoformat()})")


def _guarded(handler: Callable[[ToolInvocation], ToolOutcome]) -> Callable[[ToolInvocation], ToolOutcome]:
    def run(invocation: ToolInvocation) -> ToolOutcome:
        try:
            return handler(invocation)
        except _BadValueError as error:
            return ToolOutcome.error(ToolErrorCode.INVALID_ARGUMENTS, str(error))

    return run


def _default_zone(invocation: ToolInvocation) -> str:
    return invocation.settings.get("default_timezone") or DEFAULT_TIMEZONE


def _zone(name: str) -> ZoneInfo:
    try:
        return ZoneInfo(name)
    except (ZoneInfoNotFoundError, ValueError) as error:
        raise _BadValueError(f"Unknown time zone: {name}. Use an IANA name such as Asia/Ho_Chi_Minh.") from error


def _naive(text: str) -> datetime:
    """A local date and time; an offset in the text is dropped, since the time zone argument decides."""
    try:
        return datetime.fromisoformat(text).replace(tzinfo=None)
    except ValueError as error:
        raise _BadValueError(f"Not an ISO 8601 date and time: {text}") from error


def _describe(moment: datetime, zone: ZoneInfo) -> str:
    return f"{moment.isoformat(timespec='seconds')} ({moment.strftime('%A')}, {zone.key})"
