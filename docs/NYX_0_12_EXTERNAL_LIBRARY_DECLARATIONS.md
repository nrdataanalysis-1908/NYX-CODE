# NYX 0.12 — External Library Declarations

## Declaration syntax

External libraries can publish a static contract directly in NYX source:

```nyx
extern module pricing {
    fn convert(amount: Numeric, currency: String) -> Float
    fn label(code: Integer) -> String
}

print(pricing.convert(12, "USD"))
```

A declaration introduces a module namespace and typed function signatures. Supported contract types are `Numeric`, `Integer`, `Float`, `String`, `Boolean`, `List`, `Null`, and `Any`.

## Runtime binding

The host application supplies implementations through the `external_functions` argument to `run()`. Keys use the fully qualified name `module.function`:

```python
from nyx import run

run(
    source,
    external_functions={
        "pricing.convert": lambda amount, currency: float(amount) * 5.0,
        "pricing.label": lambda code: f"SKU-{code}",
    },
)
```

NYX converts List values to Python lists at the host boundary and converts returned Python lists back to NYX Lists. Runtime argument and return values are checked against the declared contract. Missing bindings are reported when the external function is called; declarations may be analyzed without executing those functions.

## Static guarantees

- Exact function arity is checked at each call site.
- Known argument types are checked against declared parameter types.
- Declared return types participate in downstream inference.
- Unknown argument values remain conservative statically and are checked at runtime.
- Duplicate function names, unsupported types, and collisions with standard modules are rejected.

## Boundaries

This feature defines the contract and host-binding interface; it does not automatically import arbitrary Python packages, resolve package names, or install dependencies. Host applications remain responsible for selecting and supplying trusted callables.
