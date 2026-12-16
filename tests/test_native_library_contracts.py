import pytest

from nyx import run
from nyx.errors import SemanticError


def execute(source):
    output = []
    run(source, output=output.append)
    return output


@pytest.mark.parametrize(
    "source",
    [
        'import math\nmath.sqrt("wrong")',
        'import math\nmath.pow(2, "wrong")',
        'import stats\nstats.mean(["1", "2"])',
        'sum(["1", "2"])',
        'len(42)',
        'append(42, 1)',
    ],
)
def test_native_function_contracts_reject_invalid_arguments(source):
    with pytest.raises(SemanticError):
        execute(source)


def test_native_function_contracts_preserve_valid_calls_and_return_types():
    source = (
        'import math\n'
        'import stats\n'
        'print(math.sqrt(9))\n'
        'print(math.pow(2, 3))\n'
        'print(stats.mean([2, 4]))\n'
        'print(sum([1, 2, 3]))\n'
        'print(len([1, 2]))\n'
    )
    assert execute(source) == [3.0, 8.0, 3.0, 6, 2]


def test_numeric_list_contract_accepts_unknown_element_types_conservatively():
    source = (
        'fn values(items) { return sum(items) }\n'
        'print(values([1, 2, 3]))'
    )
    assert execute(source) == [6]
