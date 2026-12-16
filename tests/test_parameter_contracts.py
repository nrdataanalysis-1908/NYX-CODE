import pytest

from nyx import run
from nyx.errors import SemanticError


def execute(source):
    output = []
    run(source, output=output.append)
    return output


def test_function_parameter_numeric_contract_is_checked_at_call_site():
    with pytest.raises(SemanticError, match="numeric operands"):
        execute('fn increment(value) { return value + 1 }\nincrement("wrong")')


def test_function_parameter_boolean_contract_is_checked_at_call_site():
    with pytest.raises(SemanticError, match="boolean operands"):
        execute('fn choose(flag) { if (flag) { return 1 } else { return 0 } }\nchoose(42)')


def test_function_parameter_list_contract_is_checked_at_call_site():
    with pytest.raises(SemanticError, match="expects a List argument"):
        execute('fn size(values) { return len(values) }\nsize(42)')


def test_parameter_contracts_propagate_through_function_calls():
    source = (
        'fn inner(value) { return value + 1 }\n'
        'fn outer(item) { return inner(item) }\n'
        'outer("wrong")'
    )
    with pytest.raises(SemanticError, match="numeric operands"):
        execute(source)


def test_identity_function_preserves_argument_type_interprocedurally():
    assert execute('fn identity(value) { return value }\nprint(identity("NYX"))') == ["NYX"]


def test_identity_return_type_is_used_by_following_semantic_analysis():
    with pytest.raises(SemanticError, match="numeric operands"):
        execute('fn identity(value) { return value }\nprint(identity("NYX") + 1)')


def test_parameter_arithmetic_return_type_remains_conservative():
    assert execute('fn increment(value) { return value + 1 }\nprint(increment(4))') == [5]
