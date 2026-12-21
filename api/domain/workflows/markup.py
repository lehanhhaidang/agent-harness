"""Text conversions without remote resources, browser execution or XML entities."""

from datetime import UTC, datetime, timedelta
from typing import Any
from xml.etree import ElementTree as ET
from zoneinfo import ZoneInfo

from bs4 import BeautifulSoup
from defusedxml import ElementTree
from defusedxml.common import DefusedXmlException
from markdown_it import MarkdownIt
from markdownify import markdownify
from soupsieve import SelectorSyntaxError

from domain.workflows.collections import CollectionError
from domain.workflows.transform_nodes import DateTime, Html


def date_time(config: DateTime, text: str) -> str:
    try:
        date = datetime.fromisoformat(text)
        if date.tzinfo is None:
            if not config.timezone:
                raise CollectionError("timezone_required", "Expected an explicit UTC offset or timezone.")
            local = date.replace(tzinfo=ZoneInfo(config.timezone))
            if local.astimezone(UTC).astimezone(local.tzinfo).replace(tzinfo=None) != date:
                raise CollectionError("invalid_time", "Nonexistent local time.")
            if local.utcoffset() != local.replace(fold=1).utcoffset():
                raise CollectionError("ambiguous_time", "Provide a UTC offset for this local time.")
            date = local
        result = (date.astimezone(UTC) + timedelta(seconds=config.seconds)).astimezone(ZoneInfo(config.destination))
        return result.strftime(config.format) if config.format else result.isoformat()
    except CollectionError:
        raise
    except (OverflowError, ValueError) as error:
        raise CollectionError("invalid_time", "Expected an ISO 8601 date and a valid format.") from error


def _clean(text: str) -> BeautifulSoup:
    document = BeautifulSoup(text, "html.parser")
    for element in document.select("script,style,iframe,object,embed"):
        element.decompose()
    return document


def extract(config: Html, text: str) -> Any:
    try:
        nodes = _clean(text).select(config.selector, limit=0 if config.many else 1)
    except (SelectorSyntaxError, NotImplementedError) as error:
        raise CollectionError("invalid_selector", "Expected a CSS selector.") from error
    results = [node.get(config.attribute) if config.attribute else node.get_text(" ", strip=True) for node in nodes]
    if config.many:
        return results
    return results[0] if results else None


def markdown(text: str, *, reverse: bool) -> str:
    if reverse:
        return markdownify(str(_clean(text)), heading_style="ATX")
    return MarkdownIt("commonmark", {"html": False}).render(text)


def _encode(element: ET.Element) -> dict[str, Any]:
    return {
        "tag": element.tag,
        "attributes": element.attrib,
        "text": element.text,
        "tail": element.tail,
        "children": [_encode(child) for child in element],
    }


def _decode(value: dict[str, Any]) -> ET.Element:
    if not isinstance(value, dict) or not isinstance(value.get("attributes", {}), dict):
        raise ValueError("element")
    node = ET.Element(value["tag"], value.get("attributes", {}))
    node.text = value.get("text")
    node.tail = value.get("tail")
    for child in value.get("children", []):
        node.append(_decode(child))
    return node


def xml(value: Any, *, reverse: bool) -> Any:
    """Repeated children and mixed text retain their order. Verify exported names by round-tripping."""
    try:
        if reverse:
            node = _decode(value)
            text = ET.tostring(node, encoding="unicode")
            if _encode(ElementTree.fromstring(text, forbid_dtd=True)) != _encode(node):
                raise ValueError("round_trip")
            return text
        return _encode(ElementTree.fromstring(value, forbid_dtd=True))
    except (
        ET.ParseError,
        DefusedXmlException,
        TypeError,
        AttributeError,
        ValueError,
        KeyError,
        RecursionError,
    ) as error:
        raise CollectionError("invalid_xml", "Expected a safe XML document or element tree.") from error
