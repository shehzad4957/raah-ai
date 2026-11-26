import pytest
from pydantic import TypeAdapter, ValidationError

from app.schemas.enums import ConditionOperator, ConditionType
from app.schemas.opportunity import ConditionNode, GroupNode, NumberValue, RequirementNode, TextSetValue, iter_conditions

NODE = TypeAdapter(RequirementNode)


def min_percentage(value: float, unit: str = "percent", op: ConditionOperator = ConditionOperator.GTE) -> ConditionNode:
    return ConditionNode(
        condition_type=ConditionType.MIN_PERCENTAGE,
        operator=op,
        value=NumberValue(value=value, unit=unit),
        description=f"At least {value}% marks",
    )


def test_valid_min_percentage_condition() -> None:
    assert min_percentage(60).value.value == 60


@pytest.mark.parametrize(
    "build",
    [
        lambda: min_percentage(60, op=ConditionOperator.LTE),  # wrong operator for a minimum
        lambda: min_percentage(60, unit="marks"),  # unit mismatch: percent vs marks are not interchangeable
        lambda: min_percentage(101),  # impossible percentage
        lambda: ConditionNode(condition_type=ConditionType.DOMICILE, operator=ConditionOperator.IN,
                              value=NumberValue(value=1, unit="marks"), description="wrong value kind"),
        lambda: ConditionNode(condition_type=ConditionType.REGION, operator=ConditionOperator.IN, description="missing value"),
        lambda: ConditionNode(condition_type=ConditionType.OTHER, operator=ConditionOperator.EQ, description="other with operator"),
    ],
)
def test_inconsistent_conditions_are_rejected(build) -> None:
    with pytest.raises(ValidationError):
        build()


def test_marks_total_is_only_valid_for_marks_and_not_below_the_minimum() -> None:
    assert NumberValue(value=660, unit="marks", out_of=1100).out_of == 1100
    with pytest.raises(ValidationError):
        NumberValue(value=60, unit="percent", out_of=100)
    with pytest.raises(ValidationError):
        NumberValue(value=1200, unit="marks", out_of=1100)


def test_other_condition_is_unstructured() -> None:
    node = ConditionNode(condition_type=ConditionType.OTHER, description="Must demonstrate financial need through an interview")
    assert node.operator is None and node.value is None


def test_nested_and_or_tree_parses_from_camel_case_json() -> None:
    tree = NODE.validate_python(
        {
            "nodeType": "And",
            "children": [
                {"nodeType": "Condition", "conditionType": "Domicile", "operator": "In",
                 "value": {"kind": "text_set", "values": ["Gilgit-Baltistan"]}, "description": "GB domicile"},
                {
                    "nodeType": "Or",
                    "children": [
                        {"nodeType": "Condition", "conditionType": "MinPercentage", "operator": "Gte",
                         "value": {"kind": "number", "value": 60, "unit": "percent"}, "description": "60% in FSc"},
                        {"nodeType": "Condition", "conditionType": "MinMarks", "operator": "Gte",
                         "value": {"kind": "number", "value": 660, "unit": "marks"}, "description": "660 marks"},
                    ],
                },
            ],
        }
    )

    assert isinstance(tree, GroupNode) and tree.node_type == "And"
    assert isinstance(tree.children[1], GroupNode) and tree.children[1].node_type == "Or"
    assert [c.condition_type for c in iter_conditions(tree)] == [
        ConditionType.DOMICILE, ConditionType.MIN_PERCENTAGE, ConditionType.MIN_MARKS]
    assert isinstance(tree.children[0].value, TextSetValue)


def test_empty_group_and_unknown_node_type_are_rejected() -> None:
    with pytest.raises(ValidationError):
        NODE.validate_python({"nodeType": "And", "children": []})
    with pytest.raises(ValidationError):
        NODE.validate_python({"nodeType": "Xor", "children": []})
