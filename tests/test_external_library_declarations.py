import pytest

from nyx import run
from nyx.errors import RuntimeNyxError, SemanticError


CONTRACT = (
    "extern module pricing {\n"
    "    fn convert(amount: Numeric, currency: String) -> Float\n"
    "    fn label(code: Integer) -> String\n"
    "}\n"
)


def execute(source, external_functions=None):
    output = []
    run(source, output=output.append, external_functions=external_functions)
    return output


def test_external_contract_executes_registered_runtime_bindings():
    source = CONTRACT + 'print(pricing.convert(12, "USD"))\nprint(pricing.label(7))'
    bindings = {
        "pricing.convert": lambda amount, currency: float(amount) * 5.0,
        "pricing.label": lambda code: f"SKU-{code}",
    }
    assert execute(source, bindings) == [60.0, "SKU-7"]


@pytest.mark.parametrize(
    "call",
    [
        'pricing.convert("12", "USD")',
        'pricing.convert(12, 7)',
        'pricing.convert(12)',
        'pricing.label(1.5)',
    ],
)
def test_external_contract_rejects_invalid_arguments_statically(call):
    with pytest.raises(SemanticError):
        execute(CONTRACT + call)


def test_external_contract_return_type_flows_into_static_analysis():
    with pytest.raises(SemanticError, match="numeric operands"):
        execute(CONTRACT + 'print(pricing.label(3) + 1)')


def test_external_contract_requires_runtime_binding_only_when_called():
    assert execute(CONTRACT + 'print(1)') == [1]
    with pytest.raises(RuntimeNyxError, match="has no runtime binding"):
        execute(CONTRACT + 'pricing.convert(1, "USD")')


def test_external_contract_checks_runtime_argument_and_return_values():
    with pytest.raises(RuntimeNyxError, match="expects Numeric argument 1"):
        execute(
            CONTRACT + 'fn mystery() { if (true) { return "not numeric" } else { return "unknown" } }\\npricing.convert(mystery(), "USD")',
            {"pricing.convert": lambda amount, currency: float(amount)},
        )
    with pytest.raises(RuntimeNyxError, match="violated its declared Float return contract"):
        execute(
            CONTRACT + 'pricing.convert(1, "USD")',
            {"pricing.convert": lambda amount, currency: "not a float"},
        )


def test_external_contract_rejects_unknown_types_and_standard_module_conflicts():
    with pytest.raises(SemanticError, match="Unsupported external contract type"):
        execute("extern module pricing { fn quote(value: Decimal) -> Float }")
    with pytest.raises(SemanticError, match="conflicts with a standard module"):
        execute("extern module math { fn quote(value: Numeric) -> Float }")
