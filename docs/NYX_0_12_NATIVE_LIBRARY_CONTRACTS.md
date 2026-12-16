# NYX 0.12 — Native Library Contracts

## Scope

This increment formalizes static contracts for NYX native functions and standard modules. The contract registry is consumed by the same call-site validator used for inferred user-function parameter constraints.

## Contract model

Each native callable declares:
- exact arity;
- parameter constraints by zero-based argument position;
- a return type when it is statically stable.

Supported parameter constraints are Numeric, Boolean, Integer, List, and NumericList. NumericList requires a List whose known element type is numeric; Unknown element types remain conservative and are still checked at runtime.

## Covered callables

- Built-ins: len, append, sum, mean, min, max.
- math: sqrt, abs, floor, ceil, sin, cos, log, pow.
- stats: mean, median, variance, standard_deviation.

Return inference remains specialized where necessary: abs preserves its argument type, sum derives its numeric result from known list elements, and min/max preserve the known list element type.

## Boundaries

This registry describes the native functions shipped with NYX. It does not introduce arbitrary third-party package loading or a user-authored external-library declaration syntax. Project-local NYX modules continue to expose their statically analyzed public signatures. Unknown values and dynamic behavior remain subject to runtime validation.

## Validation

Regression tests cover invalid argument types, numeric-list element validation, valid calls, and conservative handling of Unknown element types.
