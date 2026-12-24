"""Pictures of charts: https://quickchart.io/documentation/usage/post-endpoint/"""

from collections.abc import Iterable, Mapping
from typing import Any

from services.workflows.integrations.base import Call, Integration, Row
from services.workflows.run_contracts import NodeFailedError

_LOOK = {
    "background_color": "backgroundColor",
    "border_color": "borderColor",
    "fill": "fill",
    "point_style": "pointStyle",
}


_FROM_ZERO = {
    kind: {"options": {"scales": {axis: [{"ticks": {"beginAtZero": True}}]}}}
    for kind, axis in (("bar", "yAxes"), ("horizontalBar", "xAxes"))
}
"""Else the shortest bar has no length."""


def _series(kind: str, label: str, data: Any, values: Mapping[str, Any]) -> Row:
    look = {theirs: values[ours] for ours, theirs in _LOOK.items() if ours in values}
    return {"type": kind, "label": label, "data": data, **look}


def _column(row: Row, path: str) -> Any:
    value: Any = row
    for part in path.split("."):
        if not isinstance(value, Mapping) or part not in value:
            raise NodeFailedError("path_missing", f"A row has no column {path}.")
        value = value[part]
    return value


def _chart(call: Call) -> Iterable[Row]:
    values = call.values
    kind = "horizontalBar" if values["type"] == "bar" and values.get("horizontal") else values["type"]
    if values["mode"] == "columns":
        labels = [_column(row, values["label_column"]) for row in call.rows]
        columns = [str(name) for name in values["value_columns"]]
        series = [_series(kind, name, [_column(row, name) for row in call.rows], values) for name in columns]
    else:
        labels = values["labels"]
        series = [_series(kind, each.get("label", "Chart"), each["data"], each) for each in call.every]
    body = {
        "chart": {"type": kind, "data": {"labels": labels, "datasets": series}, **_FROM_ZERO.get(kind, {})},
        "width": values["width"],
        "height": values["height"],
        "devicePixelRatio": values["device_pixel_ratio"],
        "format": values["format"],
        "backgroundColor": values.get("chart_background", "transparent"),
    }
    picture = call.api.raw("POST", "/chart", body=body)
    return [{"file": call.save(f"{values['filename']}.{values['format']}", picture)}]


QUICKCHART = Integration("https://quickchart.io", {"chart": _chart}, at_once=frozenset({"chart"}))
