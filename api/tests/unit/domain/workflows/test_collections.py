"""W1 strict paths, registration, source identity and limits."""

import pytest
from pydantic import ValidationError

from domain.workflows.checks import publish_problems
from domain.workflows.collections import Binding, CollectionContext, CollectionError, FilterSettings, Rule, filter_rows
from domain.workflows.graph import GraphShapeError, dump, parse
from domain.workflows.nodes import REGISTRY, register
from enums.workflows import NodeType

CONTEXT = CollectionContext("run", 4096)
SOURCE = Binding(node_key="start", port="out", path=["body", "jobs"])
SCOPE = {"start": {"body": {"jobs": [{"score": 41}, {"score": 82}, {"score": 75}]}}}


def settings(threshold: int = 75) -> FilterSettings:
    return FilterSettings(
        source=SOURCE, match="all", rules=[Rule(kind="number", path=["score"], operator="ge", value=threshold)]
    )


def test_filter_order_and_identity() -> None:
    output = filter_rows(settings(), SCOPE, CONTEXT)
    assert [x["json"]["score"] for x in output["items"]] == [82, 75]
    assert [x["sources"][0]["index"] for x in output["items"]] == [1, 2]
    assert filter_rows(settings(90), SCOPE, CONTEXT) == {"received": 3, "kept": 0, "removed": 3, "items": []}


@pytest.mark.parametrize("value", [False, 0, "", None])
def test_typed_path_preserves_falsy_values(value: object) -> None:
    binding = Binding(node_key="a", port="out", path=["a.b", 0, "0"])
    assert binding.resolve({"a": {"a.b": [{"0": value}]}}) == value
    with pytest.raises(CollectionError, match="a.b"):
        binding.resolve({"a": {"a.b": {"0": {"0": value}}}})


def test_missing_and_null_are_distinct() -> None:
    rules = [Rule(kind="presence", path=["a"], operator=op) for op in ["null", "missing"]]
    assert [rule.evaluate({"a": None}, 0) for rule in rules] == [True, False]
    assert [rule.evaluate({}, 0) for rule in rules] == [False, True]


@pytest.mark.parametrize("value", ["82", True, float("inf"), None])
def test_type_error_at_second_item(value: object) -> None:
    with pytest.raises(CollectionError, match="Item 2.*score.*number"):
        settings().rules[0].evaluate({"score": value}, 1)


def test_reject_incompatible_operator_and_duplicate_registration() -> None:
    with pytest.raises(ValidationError):
        Rule(kind="boolean", operator="ge", path=["value"], value=True)
    entry = REGISTRY[NodeType.FILTER, 1]
    with pytest.raises(ValueError, match="Duplicate"):
        register([entry, entry])


def test_rows_are_limited_by_size_and_not_by_number() -> None:
    with pytest.raises(CollectionError) as caught:
        filter_rows(settings(), SCOPE, CollectionContext("run", 32))
    assert caught.value.code == "payload_limit_exceeded"

    many = {"start": {"body": {"jobs": [{"score": 90}] * 2000}}}
    assert len(filter_rows(settings(), many, CollectionContext("run", 1024 * 1024))["items"]) == 2000


def test_version_is_required_and_unknown_version_is_preserved() -> None:
    with pytest.raises(GraphShapeError):
        parse({"nodes": []}, 10)
    graph = parse({"version": 1, "nodes": [{"key": "start", "type": "start", "version": 42}]}, 10)
    assert dump(graph)["nodes"][0]["version"] == 42
    assert "node_version_unavailable" in {p.code for p in publish_problems(graph)}


def test_metadata_counts_towards_limit_and_input_cannot_supply_identity() -> None:
    raw = {"score": 82, "id": "user", "sources": ["user data"]}
    scope = {"start": {"body": {"jobs": [raw]}}}
    context = CollectionContext("run", 100)
    context.check([raw])
    with pytest.raises(CollectionError) as caught:
        filter_rows(settings(), scope, context)
    assert caught.value.code == "payload_limit_exceeded"
    item = filter_rows(settings(), scope, CONTEXT)["items"][0]
    assert item["json"] == raw
    assert item["id"] != "user"
    assert item["sources"][0]["node_key"] == "start"
