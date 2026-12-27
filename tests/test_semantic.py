import pytest

from nyx import Lexer, Parser, SemanticAnalyzer, run
from nyx.semantic import INTEGER, STRING
from nyx.errors import RuntimeNyxError, SemanticError


def execute(source):
    output = []
    run(source, output=output.append)
    return output


def test_semantic_errors_are_reported_before_execution():
    with pytest.raises(SemanticError, match="numeric operands"):
        execute('print(10 + "five")')


def test_semantic_analyzer_rejects_non_boolean_condition():
    with pytest.raises(SemanticError, match="boolean operands"):
        execute('if (42) { print("no") }')


def test_semantic_analyzer_rejects_undefined_names():
    with pytest.raises(SemanticError, match="Undefined variable 'missing'"):
        execute('print(missing)')


def test_semantic_analyzer_rejects_duplicate_declarations():
    with pytest.raises(SemanticError, match="already declared"):
        execute('let value = 1\nlet value = 2')


def test_semantic_analyzer_rejects_return_outside_function():
    with pytest.raises(SemanticError, match="outside a function"):
        execute('return 1')


def test_semantic_analyzer_checks_list_index_type():
    with pytest.raises(SemanticError, match="Integer values"):
        execute('let values = [10]\nprint(values[0.5])')


def test_semantic_analyzer_checks_for_iterable_type():
    with pytest.raises(SemanticError, match="requires a List iterable"):
        execute('for (let value in 10) { print(value) }')


def test_semantic_analyzer_checks_native_aggregation_element_types():
    with pytest.raises(SemanticError, match="only numeric values"):
        execute('sum([1, "two", 3])')


def test_semantic_analyzer_checks_known_function_arity():
    with pytest.raises(SemanticError, match="expects 2 argument"):
        execute('fn add(a, b) { return a + b }\nadd(1)')


def test_inferred_numeric_parameter_constraint_rejects_invalid_call():
    with pytest.raises(SemanticError, match="inferred numeric parameter constraint"):
        execute('fn increment(value) { return value + 1 }\nprint(increment("x"))')


def test_inferred_boolean_parameter_constraint_rejects_invalid_call():
    source = 'fn choose(flag) { if (flag) { return 1 } return 0 }\nchoose(1)'
    with pytest.raises(SemanticError, match="inferred boolean parameter constraint"):
        execute(source)


def test_inferred_list_parameter_constraint_rejects_invalid_call():
    source = 'fn first(values) { return values[0] }\nfirst(10)'
    with pytest.raises(SemanticError, match="inferred List parameter constraint"):
        execute(source)


def test_unconstrained_parameter_remains_dynamic():
    assert execute('fn identity(value) { return value }\nprint(identity("NYX"))') == ["NYX"]


def test_numeric_promotion_remains_valid():
    assert execute('let result = 2 + 3.5\nprint(result)') == [5.5]


def test_heterogeneous_lists_remain_valid_general_collections():
    assert execute('let values = [1, "NYX", true, null]\nprint(values[1])') == ["NYX"]


def test_list_mutation_keeps_runtime_aggregation_validation():
    with pytest.raises(RuntimeNyxError, match="only numeric values"):
        execute('let values = [1, 2]\nappend(values, "three")\nsum(values)')


def test_dynamic_function_return_is_not_guessed():
    assert execute('fn identity(value) { return value }\nprint(identity("NYX"))') == ["NYX"]


def test_recursive_return_type_remains_dynamic_until_runtime():
    source = (
        'fn descend(n) { if (n <= 0) { return "done" } '
        'return descend(n - 1) }\n'
        'print(descend(3))'
    )
    assert execute(source) == ["done"]



def test_semantic_analyzer_rejects_undefined_name_inside_function():
    with pytest.raises(SemanticError, match="Undefined variable 'missing'"):
        execute('fn broken() { return missing }')


def test_function_can_reference_a_later_binding_in_its_captured_scope():
    source = 'fn read_value() { return later }\nlet later = 42\nprint(read_value())'
    assert execute(source) == [42]


def test_numeric_union_promotes_to_float():
    source = 'let value = 1\nvalue = 2.5\nprint(value + 1)'
    assert execute(source) == [3.5]



def test_semantic_analysis_preserves_constant_short_circuiting():
    source = 'print(false and missing)\nprint(true or (1 + "invalid"))'
    assert execute(source) == [False, True]



def test_list_reassignment_merges_element_types_without_losing_list_identity():
    assert execute('let values = [1, 2]\nvalues = ["a", "b"]\nprint(len(values))') == [2]


def test_list_reassignment_preserves_union_element_validation():
    with pytest.raises(SemanticError, match="numeric operands"):
        execute('let values = [1, 2]\nvalues = ["a", "b"]\nprint(values[0] + 1)')


def test_recursive_function_infers_parameter_constraints():
    source = (
        "fn factorial(n) { if (n <= 1) { return 1 } "
        "return n * factorial(n - 1) }\n"
        'factorial("six")'
    )
    with pytest.raises(SemanticError, match="inferred numeric parameter constraint"):
        execute(source)


def test_mutually_recursive_functions_preserve_numeric_parameter_contracts():
    source = (
        "fn is_even(n) { if (n <= 0) { return true } return is_odd(n - 1) }\n"
        "fn is_odd(n) { if (n <= 0) { return false } return is_even(n - 1) }\n"
        'is_even("eight")'
    )
    with pytest.raises(SemanticError, match="inferred numeric parameter constraint"):
        execute(source)


def test_mutually_recursive_functions_execute_with_valid_arguments():
    source = (
        "fn is_even(n) { if (n <= 0) { return true } return is_odd(n - 1) }\n"
        "fn is_odd(n) { if (n <= 0) { return false } return is_even(n - 1) }\n"
        "print(is_even(8))\n"
        "print(is_odd(7))"
    )
    assert execute(source) == [True, True]


def test_parameter_constraints_propagate_through_forwarded_call_chains():
    source = (
        "fn increment(value) { return value + 1 }\n"
        "fn relay(value) { return increment(value) }\n"
        "fn relay_again(value) { return relay(value) }\n"
        'relay_again("not numeric")'
    )
    with pytest.raises(SemanticError, match="inferred numeric parameter constraint"):
        execute(source)


def test_parameter_constraints_propagate_to_forward_declared_callees():
    source = (
        "fn relay(value) { return increment(value) }\n"
        "fn increment(value) { return value + 1 }\n"
        'relay("not numeric")'
    )
    with pytest.raises(SemanticError, match="inferred numeric parameter constraint"):
        execute(source)


def test_nested_same_name_functions_keep_independent_parameter_contracts():
    source = (
        "fn numeric_wrapper(value) { "
        "fn helper(item) { return item + 1 } "
        "return helper(value) }\n"
        "fn list_wrapper(value) { "
        "fn helper(item) { return len(item) } "
        "return helper(value) }\n"
        "numeric_wrapper([1, 2])"
    )
    with pytest.raises(SemanticError, match="inferred numeric parameter constraint"):
        execute(source)


def test_forward_declared_function_return_type_propagates_to_callers():
    source = (
        "fn wrapper() { return actual() }\n"
        'fn actual() { return "text" }'
    )
    analyzer = SemanticAnalyzer()
    analyzer.analyze(Parser(Lexer(source).scan_tokens()).parse())
    assert analyzer.scopes[0]["wrapper"].return_type == STRING


def test_chained_forward_function_return_types_converge():
    source = (
        "fn first() { return second() }\n"
        "fn second() { return third() }\n"
        "fn third() { return 42 }\n"
        "print(first())"
    )
    analyzer = SemanticAnalyzer()
    analyzer.analyze(Parser(Lexer(source).scan_tokens()).parse())
    assert analyzer.scopes[0]["first"].return_type == INTEGER
    assert execute(source) == [42]


def test_conditional_function_return_infers_same_type_when_all_branches_return():
    source = (
        'fn choose(flag) { if (flag) { return "yes" } else { return "no" } }'
    )
    analyzer = SemanticAnalyzer()
    analyzer.analyze(Parser(Lexer(source).scan_tokens()).parse())
    assert analyzer.scopes[0]["choose"].return_type == STRING


def test_conditional_function_return_infers_union_when_all_branches_return():
    source = (
        'fn choose(flag) { if (flag) { return 1 } else { return "one" } }'
    )
    analyzer = SemanticAnalyzer()
    analyzer.analyze(Parser(Lexer(source).scan_tokens()).parse())
    result_type = analyzer.scopes[0]["choose"].return_type
    assert result_type.name == "Union"
    assert result_type.members == frozenset({INTEGER, STRING})


def test_conditional_return_without_complete_fallback_remains_unknown():
    source = 'fn maybe(flag) { if (flag) { return 1 } }'
    analyzer = SemanticAnalyzer()
    analyzer.analyze(Parser(Lexer(source).scan_tokens()).parse())
    assert analyzer.scopes[0]["maybe"].return_type.name == "Unknown"


def test_conditional_return_with_unconditional_fallback_infers_union():
    source = 'fn choose(flag) { if (flag) { return 1 } return "one" }'
    analyzer = SemanticAnalyzer()
    analyzer.analyze(Parser(Lexer(source).scan_tokens()).parse())
    result_type = analyzer.scopes[0]["choose"].return_type
    assert result_type.name == "Union"
    assert result_type.members == frozenset({INTEGER, STRING})


def test_conditional_return_with_unresolved_call_does_not_publish_partial_type():
    source = (
        'fn choose(flag) { if (flag) { return choose(flag) } else { return 1 } }'
    )
    analyzer = SemanticAnalyzer()
    analyzer.analyze(Parser(Lexer(source).scan_tokens()).parse())
    assert analyzer.scopes[0]["choose"].return_type.name == "Unknown"

def test_multiple_conditional_forward_call_returns_keep_distinct_types():
    source = (
        "fn choose(flag) { "
        "if (flag) { return number_value() } "
        "else { return text_value() } }\n"
        "fn number_value() { return 7 }\n"
        'fn text_value() { return "seven" }'
    )
    analyzer = SemanticAnalyzer()
    analyzer.analyze(Parser(Lexer(source).scan_tokens()).parse())
    result_type = analyzer.scopes[0]["choose"].return_type
    assert result_type.name == "Union"
    assert result_type.members == frozenset({INTEGER, STRING})


def test_forward_call_inside_compound_return_expression_is_inferred():
    source = (
        "fn calculate() { return base_value() + 1 }\n"
        "fn base_value() { return 41 }"
    )
    analyzer = SemanticAnalyzer()
    analyzer.analyze(Parser(Lexer(source).scan_tokens()).parse())
    assert analyzer.scopes[0]["calculate"].return_type == INTEGER
    assert execute(source + "\nprint(calculate())") == [42]

def test_nested_conditional_returns_infer_union_when_every_path_returns():
    source = (
        "fn classify(first, second) { "
        "if (first) { "
        'if (second) { return 1 } else { return "two" } '
        "} else { return 3 } }"
    )
    analyzer = SemanticAnalyzer()
    analyzer.analyze(Parser(Lexer(source).scan_tokens()).parse())
    result_type = analyzer.scopes[0]["classify"].return_type
    assert result_type.name == "Union"
    assert result_type.members == frozenset({INTEGER, STRING})


def test_return_inside_loop_does_not_guarantee_function_return_type():
    source = 'fn maybe(values) { for (let item in values) { return item } }'
    analyzer = SemanticAnalyzer()
    analyzer.analyze(Parser(Lexer(source).scan_tokens()).parse())
    assert analyzer.scopes[0]["maybe"].return_type.name == "Unknown"

 
def test_unreachable_return_after_direct_return_does_not_expand_return_union():
    source = 'fn value() { return 1; return "unreachable" }'
    analyzer = SemanticAnalyzer()
    analyzer.analyze(Parser(Lexer(source).scan_tokens()).parse())
    assert analyzer.scopes[0]["value"].return_type == INTEGER


def test_unreachable_return_after_exhaustive_conditional_is_ignored():
    source = (
        'fn value(flag) { if (flag) { return 1 } '
        'else { return 2 } return "unreachable" }'
    )
    analyzer = SemanticAnalyzer()
    analyzer.analyze(Parser(Lexer(source).scan_tokens()).parse())
    assert analyzer.scopes[0]["value"].return_type == INTEGER


def test_unreachable_forward_call_return_does_not_defer_or_change_type():
    source = (
        'fn value() { return 1; return later() } '
        'fn later() { return "unreachable" }'
    )
    analyzer = SemanticAnalyzer()
    analyzer.analyze(Parser(Lexer(source).scan_tokens()).parse())
    assert analyzer.scopes[0]["value"].return_type == INTEGER


def test_nested_function_keeps_return_inference_after_outer_unreachable_return():
    source = 'fn outer() { return 1; fn inner() { return "text" } }'
    analyzer = SemanticAnalyzer()
    analyzer.analyze(Parser(Lexer(source).scan_tokens()).parse())
    inner_records = [record for record in analyzer.function_return_registry.values() if record[0] == "inner"]
    assert len(inner_records) == 1
    assert inner_records[0][2] == (STRING,)
    assert analyzer.scopes[0]["outer"].return_type == INTEGER


def test_nested_block_return_makes_following_return_unreachable():
    source = 'fn value() { { return 7 } return "unreachable" }'
    analyzer = SemanticAnalyzer()
    analyzer.analyze(Parser(Lexer(source).scan_tokens()).parse())
    assert analyzer.scopes[0]["value"].return_type == INTEGER
    assert execute(source + "\nprint(value())") == [7]


def test_nested_blocks_in_all_conditional_branches_guarantee_return():
    source = (
        'fn choose(flag) { '
        'if (flag) { { return 1 } } else { { return "one" } } '
        'return false }'
    )
    analyzer = SemanticAnalyzer()
    analyzer.analyze(Parser(Lexer(source).scan_tokens()).parse())
    result_type = analyzer.scopes[0]["choose"].return_type
    assert result_type.name == "Union"
    assert result_type.members == frozenset({INTEGER, STRING})


def test_conditional_return_inside_nested_block_does_not_hide_fallback():
    source = 'fn choose(flag) { { if (flag) { return 1 } } return "fallback" }'
    analyzer = SemanticAnalyzer()
    analyzer.analyze(Parser(Lexer(source).scan_tokens()).parse())
    result_type = analyzer.scopes[0]["choose"].return_type
    assert result_type.name == "Union"
    assert result_type.members == frozenset({INTEGER, STRING})


def test_loop_return_with_unconditional_fallback_infers_union():
    source = 'fn choose(flag) { while (flag) { return 1 } return "fallback" }'
    analyzer = SemanticAnalyzer()
    analyzer.analyze(Parser(Lexer(source).scan_tokens()).parse())
    result_type = analyzer.scopes[0]["choose"].return_type
    assert result_type.name == "Union"
    assert result_type.members == frozenset({INTEGER, STRING})


def test_for_loop_return_with_fallback_preserves_both_return_types():
    source = 'fn choose() { for (let item in [1]) { return item } return "empty" }'
    analyzer = SemanticAnalyzer()
    analyzer.analyze(Parser(Lexer(source).scan_tokens()).parse())
    result_type = analyzer.scopes[0]["choose"].return_type
    assert result_type.name == "Union"
    assert result_type.members == frozenset({INTEGER, STRING})


def test_conditional_returns_inside_loop_with_fallback_infer_complete_union():
    source = (
        'fn choose(flag) { '
        'while (flag) { if (flag) { return 1 } else { return "loop" } } '
        'return false }'
    )
    analyzer = SemanticAnalyzer()
    analyzer.analyze(Parser(Lexer(source).scan_tokens()).parse())
    result_type = analyzer.scopes[0]["choose"].return_type
    assert result_type.name == "Union"
    assert result_type.members == frozenset({INTEGER, STRING, BOOLEAN})


def test_nested_block_loop_return_with_fallback_matches_runtime():
    source = (
        'fn choose(values) { '
        'for (let item in values) { { return item } } '
        'return "empty" }'
    )
    analyzer = SemanticAnalyzer()
    analyzer.analyze(Parser(Lexer(source).scan_tokens()).parse())
    result_type = analyzer.scopes[0]["choose"].return_type
    assert result_type.name == "Union"
    assert result_type.members == frozenset({INTEGER, STRING})
    assert execute(source + '\\nprint(choose([9]))\\nprint(choose([]))') == [9, "empty"]
