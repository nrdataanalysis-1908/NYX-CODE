# NYX 0.12 — Module Visibility and Import Aliases

## Scope

NYX 0.12 extends project-module semantics with explicit import aliases and a public-member boundary.

## Import aliases

The grammar now accepts:

```nyx
import geometry as geo
print(geo.area(5))
```

The alias is the binding introduced into the importing scope. The original module identifier is not additionally bound.

## Public module members

Project modules expose top-level names that do not begin with an underscore. Names beginning with `_` remain internal to the module and are excluded from both the statically inspected interface and the runtime module namespace.

This is a language-level visibility convention, not a security sandbox. It prevents ordinary qualified access through the module interface; it does not claim to isolate host resources.

## Compatibility

- Existing `import module` syntax remains valid.
- Standard modules retain their existing names and behavior.
- Runtime checks remain authoritative for dynamic values.
- Module path confinement and the NYX 0.11 static interface cache remain unchanged.

## Validation

The new regression suite covers aliased function/value access, alias binding behavior, and rejection of private functions and values before execution.
