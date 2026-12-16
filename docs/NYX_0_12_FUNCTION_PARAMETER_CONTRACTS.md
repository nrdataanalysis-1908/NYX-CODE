# NYX 0.12 — Function Parameter Contracts

## Scope

This increment adds conservative parameter-contract inference and call-site validation to user-defined functions.

## Inferred contracts

The analyzer records constraints imposed on formal parameters by operations in a function body:

- Numeric: arithmetic and numeric comparisons.
- Boolean: conditions and logical operators.
- Integer: list indices.
- List: list indexing, iteration, and list-oriented built-ins.

At each statically known call, the analyzer validates the corresponding actual argument against the inferred constraints. Constraints are propagated through calls to other user-defined functions, providing a bounded form of interprocedural analysis.

## Return-type propagation

A function that directly returns one of its parameters preserves that argument's known type at the call site. Arithmetic involving an unconstrained parameter remains conservatively Unknown as a return type; the analyzer does not assume an Integer or Float result merely from an operation whose operand type is not yet known.

## Boundaries

- Dynamic and Unknown values remain subject to runtime validation.
- This is constraint propagation, not whole-program fixed-point analysis.
- Mutability, aliasing, control-flow-dependent returns, and recursive return inference remain conservative.
- No external-library contract declaration syntax is introduced in this increment.

## Validation

Regression coverage includes numeric, boolean, integer/list parameter constraints, transitive propagation, identity return types, and conservative arithmetic return inference.
