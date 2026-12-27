# NYX 0.12 — Module Visibility and Contracts

- Milestone: NYX 0.12
- Status: In progress — import aliases, conservative parameter constraints, and recursive parameter-contract regression coverage implemented
- Scope: Explicit module exports, private declarations, import aliases, and conservative parameter inference
- Compatibility target: Preserve existing NYX 0.8–0.11 programs

## 1. Goals

NYX 0.12 makes project-module interfaces explicit and gives the semantic analyzer a reliable contract for cross-module calls. The runtime namespace and static interface must agree: a member hidden from importers must not be reachable through qualified access.

## 2. Visibility model

- Existing modules without visibility modifiers retain the NYX 0.11 behavior: top-level declarations are public.
- The `export` modifier explicitly marks a top-level `let` or `fn` declaration as public.
- The `private` modifier explicitly marks a top-level declaration as module-local.
- A declaration cannot combine `export` and `private`.
- Visibility modifiers are valid only at module top level; using them inside a function or block is a semantic error.
- Duplicate declarations remain errors under the existing scope rules.
- Private declarations remain usable by other declarations inside their own module.

This compatibility rule avoids silently hiding existing top-level members in current projects.

## 3. Import aliases

Implemented syntax:

```nyx
import geometry as geo
print(geo.area(4, 5))
```

The alias is the local binding; the original module name remains the resolver target. Aliases do not enable dotted module paths, wildcard imports, or arbitrary reflection.

## 4. Static module contract

A module interface records, per public member:
- name and visibility;
- declaration kind (value or function);
- known value type;
- function arity;
- inferred parameter constraints, when soundly derivable;
- inferred return type, when soundly derivable.

Unknown or dynamic facts remain Unknown. The analyzer must not turn an absence of evidence into a type guarantee.

## 5. Parameter inference

Parameter inference is conservative and constraint-based:
- collect numeric, boolean, integer, and list constraints from operations within the function body;
- propagate inferred parameter constraints through local and imported project-module calls;
- combine compatible constraints across branches;
- retain Unknown when paths disagree or are insufficiently constrained;
- treat forwarded values from an unconstrained caller as Unknown rather than rejecting them prematurely;
- report a contradiction only when every relevant execution would violate a statically established requirement;
- do not infer a concrete parameter type merely from one call site;
- do not specialize a module function globally based on the importing program.

This keeps module contracts independent of import order and call order.

## 6. Interprocedural analysis

- Analyze function bodies using their declared/inferred parameter constraints.
- Propagate known return types through direct calls and qualified module calls.
- Preserve parameter constraints observed directly inside recursive and mutually recursive function bodies.
- Propagate known parameter constraints across statically resolved local call edges, including multi-hop forwarding chains; unresolved forward references remain conservative.
- Solve known local parameter-contract call edges with a bounded fixed-point pass, including forward declarations and recursive forwarding.
- Key local function-contract records by lexical scope identity as well as function name, preventing nested declarations with identical names from overwriting one another.
- Resolve direct function-call return expressions after declarations are known, using a bounded fixed-point pass so forward-declared and multi-hop non-recursive return contracts propagate to callers.
- Infer a concrete or union return type from conditional branches only when every reachable branch is guaranteed to return.
- Ignore return statements after a statement that already guarantees function termination, including exhaustive `if/else` branches, when collecting inferred return types; unreachable code is still semantically analyzed.
- Keep return collection isolated per function scope, so a nested function retains its own inference even when its declaration appears in unreachable code of the enclosing function.
- Preserve Unknown for incomplete conditional paths, unresolved return calls, and recursive dependencies that prevent sound inference.
- Cover recursive return paths that remain dynamic until runtime, preventing speculative return-type guarantees.
- Preserve runtime checks for all Unknown values.
- Do not execute NYX code during static analysis.

## 7. Runtime alignment

The module loader must construct the runtime module namespace from the same visibility metadata used by semantic analysis. Qualified access to a private member must fail with a source-located module-member diagnostic. Internal references within the defining module remain valid.

## 8. Cache correctness

Static interface cache keys must include the canonical module path and the analysis configuration that affects visibility or type inference. A cache entry must not be reused across incompatible source contents or analysis modes. Runtime module-instance caching remains per program execution as in NYX 0.10.

## 9. Required tests

- Legacy modules continue to expose top-level declarations.
- Explicit exports are visible to importers.
- Private values and functions are inaccessible externally but usable internally.
- Visibility modifiers are rejected outside module top level.
- Conflicting visibility modifiers are rejected.
- Import aliases bind the requested local name and preserve module resolution boundaries.
- Alias collisions produce deterministic diagnostics.
- Parameter constraints infer numeric/list/boolean requirements only when sound.
- Contradictory constraints are diagnosed.
- Recursive and mutually recursive return inference converges or safely widens to Unknown.
- Conditional return inference requires complete branch coverage and preserves Unknown for unresolved paths.
- Deferred inference tracks each call-containing return expression independently, including multiple branches and compound expressions.
- Nested conditional branches may contribute union return types when every branch returns; loop bodies do not guarantee a function return because the loop may execute zero times. A return inside a loop can still contribute to an inferred union when a later unconditional fallback guarantees that every function path returns. Nested lexical blocks preserve the same reachability rules: a guaranteed return makes later statements unreachable, while a conditional return with an uncovered path does not suppress a subsequent fallback.
- Static and runtime module namespaces agree.
- Existing standard-library behavior, module caching, cycle detection, and path confinement remain unchanged.

## 10. Non-goals

- Dotted module paths and relative imports.
- Wildcard imports.
- Type annotations, generics, overloads, or user-defined classes.
- External/native plugin loading.
- Whole-program optimization or execution during analysis.
- GitHub Linguist, editor syntax highlighting, or VS Code integration; those remain a final ecosystem task after the language core stabilizes.
