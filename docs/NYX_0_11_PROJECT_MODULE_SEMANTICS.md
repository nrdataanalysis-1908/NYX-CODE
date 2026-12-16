# NYX 0.11 — Project Module Semantics

- Milestone: NYX 0.11
- Status: Development
- Scope: Static semantic analysis across project-local module boundaries

## Objective

NYX 0.10 introduced project-local module loading, isolated module scopes, per-execution caching, and runtime cycle detection. NYX 0.11 extends the semantic analyzer so that statically knowable module interfaces are checked before program execution.

## Implemented design

- Resolve project modules relative to the importing source file.
- Preserve the resolver boundary: module files must remain inside the importing file's directory.
- Inspect both `name.nyx` and `name/__init__.nyx` entrypoints.
- Build a static interface from top-level declarations.
- Treat top-level declarations as public, matching the current runtime module namespace.
- Validate statically known member names and function arity.
- Infer and propagate types for top-level values and function return expressions when those types are statically knowable.
- Reuse a per-analysis interface cache to avoid repeatedly parsing the same module.
- Preserve runtime validation for unknown or dynamic types.
- Leave cycle execution policy to the runtime loader; incomplete interfaces encountered during static inspection remain unknown rather than being treated as complete.

## Deliberate limitations

- No explicit export/private declaration syntax.
- No import aliases or dotted module names.
- No complete interprocedural parameter inference.
- No type annotations, generics, or overload resolution.
- No configurable module roots or external/native module registration.
- No change to the language's runtime module execution model.

## Validation targets

- Unknown project-module members fail during semantic analysis.
- Known project-module function arity is checked before execution.
- Statically known values and return types flow into caller expressions.
- Sibling imports and package entrypoints remain compatible.
- Circular imports continue to be diagnosed by the runtime loader.
- Module resolution cannot escape the importing source directory.
- Existing tests and the Python 3.10–3.13 CI matrix remain green.

## Compatibility

The feature is additive. Existing NYX 0.8 language behavior, built-in `math` and `stats` modules, and NYX 0.10 project-module runtime semantics must remain unchanged.
