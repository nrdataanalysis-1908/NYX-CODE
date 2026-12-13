import pytest

from nyx import Lexer, Parser, SemanticAnalyzer, run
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


def test_unknown_function_parameter_types_remain_runtime_checked():
    with pytest.raises(RuntimeNyxError, match="numeric operands"):
        execute('fn increment(value) { return value + 1 }\nprint(increment("x"))')


def test_numeric_promotion_remains_valid():
    assert execute('let result = 2 + 3.5\nprint(result)') == [5.5]


def test_heterogeneous_lists_remain_valid_general_collections():
    assert execute('let values = [1, "NYX", true, null]\nprint(values[1])') == ["NYX"]


def test_list_mutation_keeps_runtime_aggregation_validation():
    with pytest.raises(RuntimeNyxError, match="only numeric values"):
        execute('let values = [1, 2]\nappend(values, "three")\nsum(values)')


def test_dynamic_function_return_is_not_guessed():
    assert execute('fn identity(value) { return value }\nprint(identity("NYX"))') == ["NYX"]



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

def test_uninvoked_function_does_not_change_enclosing_variable_inference():
    source = (
        'let value = 1\n'
        'fn change_value() { value = "text" }\n'
        'print(value + 1)'
    )
    assert execute(source) == [2]


def test_called_function_side_effects_remain_runtime_checked():
    source = (
        'let value = 1\n'
        'fn change_value() { value = "text" }\n'
        'change_value()\n'
        'print(value + 1)'
    )
    with pytest.raises(RuntimeNyxError, match="numeric operands") as error:
        execute(source)
    assert type(error.value) is RuntimeNyxError


def test_uninvoked_function_list_mutation_does_not_change_enclosing_inference():
    source = (
        'let values = [1, 2]\n'
        'fn add_text() { append(values, "text") }\n'
        'print(sum(values))'
    )
    assert execute(source) == [3]


def test_called_function_list_mutation_remains_runtime_checked():
    source = (
        'let values = [1, 2]\n'
        'fn add_text() { append(values, "text") }\n'
        'add_text()\n'
        'sum(values)'
    )
    with pytest.raises(RuntimeNyxError, match="only numeric values") as error:
        execute(source)
    assert type(error.value) is RuntimeNyxError

def test_non_callable_expression_is_rejected_before_argument_analysis():
    with pytest.raises(SemanticError, match="Only functions can be called"):
        execute('let value = 10\nvalue(missing)')


def test_known_function_arity_is_checked_before_argument_analysis():
    with pytest.raises(SemanticError, match="expects 2 argument"):
        execute('fn combine(a, b) { return a + b }\ncombine(missing)')



def parse_program(source):
    return Parser(Lexer(source).scan_tokens()).parse()


def test_semantic_analyzer_reuse_starts_with_fresh_scopes():
    analyzer = SemanticAnalyzer()
    analyzer.analyze(parse_program('let value = 10'))

    with pytest.raises(SemanticError, match="Undefined variable 'value'"):
        analyzer.analyze(parse_program('print(value)'))


def test_semantic_analyzer_reuse_recovers_after_failed_analysis():
    analyzer = SemanticAnalyzer()
    with pytest.raises(SemanticError, match="Undefined variable 'missing'"):
        analyzer.analyze(parse_program('fn broken() { return missing }'))

    analyzer.analyze(parse_program('let missing = 10'))


def test_nested_function_captures_its_enclosing_local_scope():
    source = (
        'fn outer() {\n'
        '  let value = 42\n'
        '  fn inner() { return value }\n'
        '  print(inner())\n'
        '}\n'
        'outer()'
    )
    assert execute(source) == [42]


def test_nested_function_resolves_shadowed_name_from_nearest_scope():
    source = (
        'let value = 1\n'
        'fn outer() {\n'
        '  let value = "inner"\n'
        '  fn inner() { return value }\n'
        '  print(inner())\n'
        '}\n'
        'outer()'
    )
    assert execute(source) == ["inner"]


def test_forward_reference_type_mismatch_is_detected_after_declarations():
    source = (
        'fn calculate() { return later + 1 }\n'
        'let later = "text"\n'
        'print(calculate())'
    )
    with pytest.raises(SemanticError, match="numeric operands"):
        execute(source)


def test_forward_reference_with_numeric_type_passes_deferred_analysis():
    source = (
        'fn calculate() { return later + 1 }\n'
        'let later = 41\n'
        'print(calculate())'
    )
    assert execute(source) == [42]


def test_nested_closure_forward_reference_uses_final_captured_type():
    source = (
        'fn outer() {\n'
        '  fn inner() { return later + 1 }\n'
        '  let later = "text"\n'
        '  print(inner())\n'
        '}\n'
        'outer()'
    )
    with pytest.raises(SemanticError, match="numeric operands"):
        execute(source)


def test_function_return_type_is_propagated_to_call_sites():
    source = (
        'fn answer() { return 41 }\n'
        'print(answer() + 1)'
    )
    assert execute(source) == [42]


def test_function_return_type_rejects_invalid_arithmetic_at_call_site():
    source = (
        'fn label() { return "NYX" }\n'
        'print(label() + 1)'
    )
    with pytest.raises(SemanticError, match="numeric operands"):
        execute(source)


def test_multiple_return_paths_are_unioned_conservatively():
    source = (
        'fn choose(flag) {\n'
        '  if (flag) { return 1 } else { return "one" }\n'
        '}\n'
        'print(choose(true) + 1)'
    )
    with pytest.raises(SemanticError, match="numeric operands"):
        execute(source)


def test_function_with_possible_fallthrough_includes_null_return_type():
    source = (
        'fn maybe(flag) {\n'
        '  if (flag) { return 1 }\n'
        '}\n'
        'print(maybe(true) + 1)'
    )
    with pytest.raises(SemanticError, match="numeric operands"):
        execute(source)


def test_nested_function_return_types_do_not_leak_into_outer_function():
    source = (
        'fn outer() {\n'
        '  fn inner() { return "text" }\n'
        '  return 10\n'
        '}\n'
        'print(outer() + 1)'
    )
    assert execute(source) == [11]


def test_chained_function_returns_converge_independent_of_declaration_order():
    source = (
        'fn first() { return second() }\n'
        'fn second() { return third() }\n'
        'fn third() { return 41 }\n'
        'print(first() + 1)'
    )
    assert execute(source) == [42]


def test_chained_function_return_type_mismatch_is_detected_at_top_level():
    source = (
        'fn first() { return second() }\n'
        'fn second() { return third() }\n'
        'fn third() { return "text" }\n'
        'print(first() + 1)'
    )
    with pytest.raises(SemanticError, match="numeric operands"):
        execute(source)


def test_recursive_function_return_remains_conservative():
    source = (
        'fn descend(value) {\n'
        '  if (value == 0) { return 1 }\n'
        '  return descend(value - 1)\n'
        '}\n'
        'print(descend(2) + 1)'
    )
    # Recursive return dependencies are not yet solved by the finite
    # non-recursive propagation pass; runtime remains authoritative.
    assert execute(source) == [2]


def test_direct_recursion_infers_return_type_from_base_case():
    source = (
        'fn descend(value) {\n'
        '  if (value == 0) { return 41 }\n'
        '  return descend(value - 1)\n'
        '}\n'
        'print(descend(2) + 1)'
    )
    assert execute(source) == [42]


def test_direct_recursion_propagates_base_case_type_mismatch():
    source = (
        'fn descend(value) {\n'
        '  if (value == 0) { return "text" }\n'
        '  return descend(value - 1)\n'
        '}\n'
        'print(descend(2) + 1)'
    )
    with pytest.raises(SemanticError, match="numeric operands"):
        execute(source)


def test_mutual_recursion_converges_return_types():
    source = (
        'fn is_even(value) {\n'
        '  if (value == 0) { return true }\n'
        '  return is_odd(value - 1)\n'
        '}\n'
        'fn is_odd(value) {\n'
        '  if (value == 0) { return false }\n'
        '  return is_even(value - 1)\n'
        '}\n'
        'print(is_even(4) and true)'
    )
    assert execute(source) == [True]


def test_mutual_recursion_propagates_incompatible_base_case_type():
    source = (
        'fn first(value) {\n'
        '  if (value == 0) { return "text" }\n'
        '  return second(value - 1)\n'
        '}\n'
        'fn second(value) {\n'
        '  if (value == 0) { return 10 }\n'
        '  return first(value - 1)\n'
        '}\n'
        'print(first(2) + 1)'
    )
    with pytest.raises(SemanticError, match="numeric operands"):
        execute(source)


def test_converged_function_return_type_updates_top_level_variable_binding():
    source = (
        'fn answer() { return 41 }\n'
        'let value = answer()\n'
        'print(value + 1)'
    )
    assert execute(source) == [42]


def test_converged_function_return_mismatch_is_detected_through_variable_binding():
    source = (
        'fn label() { return "text" }\n'
        'let value = label()\n'
        'print(value + 1)'
    )
    with pytest.raises(SemanticError, match="numeric operands"):
        execute(source)


def test_never_propagates_through_recursive_arithmetic_expression():
    source = (
        'fn spin() { return spin() + 1 }\n'
        'print(spin() + 1)'
    )
    SemanticAnalyzer().analyze(parse_program(source))


def test_never_propagates_through_recursive_logical_expression():
    source = (
        'fn spin() { return not spin() }\n'
        'print(spin() and true)'
    )
    SemanticAnalyzer().analyze(parse_program(source))


def test_never_propagates_through_recursive_call_arguments():
    source = (
        'fn spin() { return consume(spin()) }\n'
        'fn consume(value) { return value }\n'
        'print(spin() + 1)'
    )
    SemanticAnalyzer().analyze(parse_program(source))


def test_never_stops_binary_operand_analysis_in_evaluation_order():
    source = (
        'fn spin() { return spin() }\n'
        'print(spin() + missing)'
    )
    SemanticAnalyzer().analyze(parse_program(source))


def test_never_stops_call_argument_analysis_in_evaluation_order():
    source = (
        'fn spin() { return spin() }\n'
        'fn consume(first, second) { return first }\n'
        'print(consume(spin(), missing))'
    )
    SemanticAnalyzer().analyze(parse_program(source))


def test_never_stops_list_element_analysis_in_evaluation_order():
    source = (
        'fn spin() { return spin() }\n'
        'let values = [spin(), missing]'
    )
    SemanticAnalyzer().analyze(parse_program(source))


def test_unreachable_return_does_not_contaminate_function_return_type():
    source = (
        'fn answer() {\n'
        '  return 41\n'
        '  return "unreachable"\n'
        '}\n'
        'print(answer() + 1)'
    )
    assert execute(source) == [42]


def test_unreachable_statement_after_return_is_not_analyzed():
    source = (
        'fn answer() {\n'
        '  return 41\n'
        '  print(missing)\n'
        '}\n'
        'print(answer() + 1)'
    )
    assert execute(source) == [42]


def test_if_with_two_returning_branches_guarantees_function_return():
    source = (
        'fn choose(flag) {\n'
        '  if (flag) { return 41 } else { return 42 }\n'
        '}\n'
        'print(choose(true) + 1)'
    )
    assert execute(source) == [42]


def test_function_with_provably_endless_loop_infers_never():
    source = (
        'fn spin() { while (true) { print(1) } }\n'
        'print(spin() + 1)'
    )
    SemanticAnalyzer().analyze(parse_program(source))


def test_function_returning_from_endless_loop_does_not_include_null():
    source = (
        'fn answer() { while (true) { return 41 } }\n'
        'print(answer() + 1)'
    )
    assert execute(source) == [42]


def test_conditional_return_inside_endless_loop_excludes_fallthrough_null():
    source = (
        'fn answer(flag) {\n'
        '  while (true) {\n'
        '    if (flag) { return 41 }\n'
        '  }\n'
        '}\n'
        'print(answer(true) + 1)'
    )
    assert execute(source) == [42]



def test_converged_function_return_mismatch_is_checked_inside_if_branch():
    source = (
        'fn label() { return "text" }\n'
        'if (true) { print(label() + 1) }'
    )
    with pytest.raises(SemanticError, match="numeric operands"):
        execute(source)


def test_converged_function_return_updates_local_binding_inside_block():
    source = (
        'fn answer() { return 41 }\n'
        'if (true) {\n'
        '  let value = answer()\n'
        '  print(value + 1)\n'
        '}'
    )
    assert execute(source) == [42]


def test_converged_function_return_mismatch_is_checked_through_local_binding():
    source = (
        'fn label() { return "text" }\n'
        'if (true) {\n'
        '  let value = label()\n'
        '  print(value + 1)\n'
        '}'
    )
    with pytest.raises(SemanticError, match="numeric operands"):
        execute(source)


def test_converged_function_return_mismatch_is_checked_inside_while_body():
    source = (
        'fn label() { return "text" }\n'
        'while (false) { print(label() + 1) }'
    )
    with pytest.raises(SemanticError, match="numeric operands"):
        execute(source)


def test_converged_function_return_mismatch_is_checked_inside_for_body():
    source = (
        'fn label() { return "text" }\n'
        'for (let item in [1]) { print(label() + 1) }'
    )
    with pytest.raises(SemanticError, match="numeric operands"):
        execute(source)


def test_converged_function_return_updates_binding_inside_while_body():
    source = (
        'fn answer() { return 41 }\n'
        'while (false) {\n'
        '  let value = answer()\n'
        '  print(value + 1)\n'
        '}'
    )
    assert execute(source) == []


def test_nested_function_return_converges_with_enclosing_function():
    source = (
        'fn outer() {\n'
        '  fn inner() { return 41 }\n'
        '  return inner() + 1\n'
        '}\n'
        'print(outer() + 1)'
    )
    assert execute(source) == [43]


def test_nested_function_return_mismatch_reaches_enclosing_call_site():
    source = (
        'fn outer() {\n'
        '  fn inner() { return "text" }\n'
        '  return inner() + 1\n'
        '}\n'
        'print(outer() + 1)'
    )
    with pytest.raises(SemanticError, match="numeric operands"):
        execute(source)


def test_nested_function_return_mismatch_survives_while_recheck():
    source = (
        'while (false) {\n'
        '  fn label() { return "text" }\n'
        '  print(label() + 1)\n'
        '}'
    )
    with pytest.raises(SemanticError, match="numeric operands"):
        execute(source)


def test_nested_function_return_mismatch_survives_for_recheck():
    source = (
        'for (let item in [1]) {\n'
        '  fn label() { return "text" }\n'
        '  print(label() + 1)\n'
        '}'
    )
    with pytest.raises(SemanticError, match="numeric operands"):
        execute(source)


def test_conditional_nested_function_return_type_reaches_enclosing_call():
    source = (
        'fn outer(flag) {\n'
        '  if (flag) {\n'
        '    fn inner() { return "text" }\n'
        '    return inner() + 1\n'
        '  }\n'
        '  return 1\n'
        '}\n'
        'print(outer(true) + 1)'
    )
    with pytest.raises(SemanticError, match="numeric operands"):
        execute(source)


def test_nested_sibling_forward_reference_converges_inside_function():
    source = (
        'fn outer() {\n'
        '  fn first() { return second() }\n'
        '  fn second() { return 41 }\n'
        '  return first()\n'
        '}\n'
        'print(outer() + 1)'
    )
    assert execute(source) == [42]


def test_nested_function_captures_block_binding_after_recheck():
    source = (
        'if (true) {\n'
        '  let base = 40\n'
        '  fn answer() { return base + 1 }\n'
        '  print(answer() + 1)\n'
        '}'
    )
    assert execute(source) == [42]


def test_nested_function_declared_in_top_level_block_survives_recheck():
    source = (
        'if (true) {\n'
        '  fn answer() { return 41 }\n'
        '  print(answer() + 1)\n'
        '}'
    )
    assert execute(source) == [42]


def test_converged_function_return_updates_binding_inside_for_body():
    source = (
        'fn answer() { return 41 }\n'
        'for (let item in [1]) {\n'
        '  let value = answer()\n'
        '  print(value + 1)\n'
        '}'
    )
    assert execute(source) == [42]


def test_nested_mutual_recursion_converges_return_types():
    source = (
        'fn outer() {\n'
        '  fn is_even(value) {\n'
        '    if (value == 0) { return true }\n'
        '    return is_odd(value - 1)\n'
        '  }\n'
        '  fn is_odd(value) {\n'
        '    if (value == 0) { return false }\n'
        '    return is_even(value - 1)\n'
        '  }\n'
        '  return is_even(4)\n'
        '}\n'
        'print(outer() and true)'
    )
    assert execute(source) == [True]


def test_nested_mutual_recursion_propagates_incompatible_base_case():
    source = (
        'fn outer() {\n'
        '  fn first(value) {\n'
        '    if (value == 0) { return "text" }\n'
        '    return second(value - 1)\n'
        '  }\n'
        '  fn second(value) {\n'
        '    if (value == 0) { return 10 }\n'
        '    return first(value - 1)\n'
        '  }\n'
        '  return first(2)\n'
        '}\n'
        'print(outer() + 1)'
    )
    with pytest.raises(SemanticError, match="numeric operands"):
        execute(source)


def test_nested_closure_return_chain_converges_across_multiple_levels():
    source = (
        'fn outer() {\n'
        '  fn first() { return second() }\n'
        '  fn second() { return third() }\n'
        '  fn third() { return 41 }\n'
        '  return first()\n'
        '}\n'
        'print(outer() + 1)'
    )
    assert execute(source) == [42]


def test_nested_closure_captured_binding_updates_after_forward_return_convergence():
    source = (
        'fn outer() {\\n'
        '  let value = later()\\n'
        '  fn inner() { return value }\\n'
        '  return inner()\\n'
        '}\\n'
        'fn later() { return 41 }\\n'
        'print(outer() + 1)'
    )
    assert execute(source) == [42]


def test_nested_closure_forward_capture_propagates_incompatible_type():
    source = (
        'fn outer() {\\n'
        '  let value = later()\\n'
        '  fn inner() { return value }\\n'
        '  return inner()\\n'
        '}\\n'
        'fn later() { return "text" }\\n'
        'print(outer() + 1)'
    )
    with pytest.raises(SemanticError, match="numeric operands"):
        execute(source)
