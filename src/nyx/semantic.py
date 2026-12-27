"""Static semantic analysis and conservative type inference for NYX 0.8."""
from dataclasses import dataclass
from pathlib import Path

from .lexer import Lexer
from .parser import Parser

from .ast_nodes import (
    AssignStatement, Binary, BlockStatement, Call, ExpressionStatement,
    ForStatement, FunctionStatement, Grouping, IfStatement, ImportStatement, Index,
    IndexAssign, LetStatement, ListLiteral, Literal, MemberAccess, PrintStatement,
    ReturnStatement, Unary, Variable, WhileStatement,
)
from .errors import SemanticError
from .tokens import TokenType


@dataclass(frozen=True, slots=True)
class TypeInfo:
    name: str
    element: "TypeInfo | None" = None
    members: frozenset["TypeInfo"] = frozenset()
    arity: int | None = None
    callable_name: str | None = None
    module_name: str | None = None
    return_type: "TypeInfo | None" = None
    module_members: tuple[tuple[str, "TypeInfo"], ...] | None = None
    parameter_constraints: tuple[frozenset[str], ...] | None = None
    function_key: tuple[int, str] | None = None


INTEGER = TypeInfo("Integer")
FLOAT = TypeInfo("Float")
STRING = TypeInfo("String")
BOOLEAN = TypeInfo("Boolean")
NULL = TypeInfo("Null")
UNKNOWN = TypeInfo("Unknown")
FUNCTION = TypeInfo("Function")
LIST_UNKNOWN = TypeInfo("List", element=UNKNOWN)


def _union(types):
    flattened = set()
    for item in types:
        if item == UNKNOWN:
            return UNKNOWN
        if item.name == "Union":
            flattened.update(item.members)
        else:
            flattened.add(item)
    if not flattened:
        return UNKNOWN
    if len(flattened) == 1:
        return next(iter(flattened))
    if all(item.name == "List" for item in flattened):
        return TypeInfo(
            "List",
            element=_union(item.element or UNKNOWN for item in flattened),
        )
    return TypeInfo("Union", members=frozenset(flattened))


def _display(type_info):
    if type_info.name == "List":
        return f"List[{_display(type_info.element or UNKNOWN)}]"
    if type_info.name == "Union":
        return " | ".join(sorted(_display(item) for item in type_info.members))
    return type_info.name


def _is_numeric(type_info):
    if type_info in (INTEGER, FLOAT):
        return True
    return type_info.name == "Union" and all(
        item in (INTEGER, FLOAT) for item in type_info.members
    )


def _contains_numeric(type_info):
    if type_info == UNKNOWN:
        return True
    if type_info.name == "Union":
        return all(_contains_numeric(item) for item in type_info.members)
    return type_info in (INTEGER, FLOAT)


def _contains_float(type_info):
    if type_info == FLOAT:
        return True
    return type_info.name == "Union" and FLOAT in type_info.members


def _contains_call(expression):
    """Whether an expression contains a call whose return type may be deferred."""
    if isinstance(expression, Call):
        return True
    if isinstance(expression, Grouping):
        return _contains_call(expression.expression)
    if isinstance(expression, Unary):
        return _contains_call(expression.right)
    if isinstance(expression, Binary):
        return _contains_call(expression.left) or _contains_call(expression.right)
    if isinstance(expression, ListLiteral):
        return any(_contains_call(item) for item in expression.elements)
    if isinstance(expression, Index):
        return _contains_call(expression.object) or _contains_call(expression.index)
    if isinstance(expression, MemberAccess):
        return _contains_call(expression.object)
    return False


def _always_returns(statement):
    """Whether every execution path through a statement returns a value."""
    if isinstance(statement, ReturnStatement):
        return True
    if isinstance(statement, BlockStatement):
        return any(_always_returns(child) for child in statement.statements)
    if isinstance(statement, IfStatement):
        return (
            statement.else_branch is not None
            and _always_returns(statement.then_branch)
            and _always_returns(statement.else_branch)
        )
    # A loop may execute zero times; its body cannot guarantee a return.
    return False


def _contains_nested_return(statement):
    if isinstance(statement, ReturnStatement):
        return True
    if isinstance(statement, BlockStatement):
        return any(_contains_nested_return(child) for child in statement.statements)
    if isinstance(statement, IfStatement):
        return (
            _contains_nested_return(statement.then_branch)
            or (statement.else_branch is not None and _contains_nested_return(statement.else_branch))
        )
    if isinstance(statement, (WhileStatement, ForStatement)):
        return _contains_nested_return(statement.body)
    # A nested function owns its own return statements.
    return False


class SemanticAnalyzer:
    """Validate statically knowable rules without replacing runtime checks."""

    _BUILTINS = {
        "len": TypeInfo("Function", arity=1, callable_name="len"),
        "append": TypeInfo("Function", arity=2, callable_name="append"),
        "sum": TypeInfo("Function", arity=1, callable_name="sum"),
        "mean": TypeInfo("Function", arity=1, callable_name="mean"),
        "min": TypeInfo("Function", arity=1, callable_name="min"),
        "max": TypeInfo("Function", arity=1, callable_name="max"),
    }

    _MODULES = {
        "math": {"pi": FLOAT, "e": FLOAT, "sqrt": (1, FLOAT), "abs": (1, UNKNOWN), "floor": (1, INTEGER), "ceil": (1, INTEGER), "sin": (1, FLOAT), "cos": (1, FLOAT), "log": (1, FLOAT), "pow": (2, FLOAT)},
        "stats": {"mean": (1, FLOAT), "median": (1, UNKNOWN), "variance": (1, FLOAT), "standard_deviation": (1, FLOAT)},
    }

    def __init__(self, allow_project_modules=False, source_path=None, module_cache=None, loading_modules=None):
        self.allow_project_modules = allow_project_modules
        self.source_path = Path(source_path).resolve() if source_path is not None else None
        self.module_cache = module_cache if module_cache is not None else {}
        self.loading_modules = loading_modules if loading_modules is not None else set()
        self.scopes = [{}]
        self.function_depth = 0
        self.function_closures = []
        self.return_types = []
        self.function_key_stack = []
        self.function_return_registry = {}
        self.pending_return_calls = []
        self.collect_return_types = True
        self.pending_names = []
        self.block_depth = 0
        self.parameter_constraints = []
        self.function_constraint_registry = {}
        self.pending_parameter_calls = []
        self.pending_parameter_validations = []

    def analyze(self, statements):
        for statement in statements:
            self._statement(statement)
        self._propagate_function_return_types()
        self._propagate_parameter_constraints()
        for token, closure_scopes in self.pending_names:
            if token.lexeme not in self._BUILTINS and not any(
                token.lexeme in scope for scope in closure_scopes
            ):
                self._error(token, f"Undefined variable '{token.lexeme}'.")

    def _error(self, token, message):
        raise SemanticError(
            f"[NYX:L{token.line}:C{token.column}] {message}"
        )

    def _declare(self, token, type_info):
        scope = self.scopes[-1]
        name = token.lexeme
        if name in scope:
            self._error(token, f"Name '{name}' is already declared in this scope.")
        scope[name] = type_info

    def _resolve(self, token):
        name = token.lexeme
        for scope in reversed(self.scopes):
            if name in scope:
                return scope[name]
        if name in self._BUILTINS:
            return self._BUILTINS[name]
        if self.function_depth:
            # Captured scope dictionaries remain live in the interpreter, so
            # declarations later in an enclosing scope may still be visible.
            self.pending_names.append((token, self.function_closures[-1]))
            return UNKNOWN
        self._error(token, f"Undefined variable '{name}'.")

    def _assign(self, token, type_info):
        name = token.lexeme
        for scope in reversed(self.scopes):
            if name in scope:
                scope[name] = _union((scope[name], type_info))
                return
        self._error(token, f"Cannot assign to undefined variable '{name}'.")

    def _validate_visibility(self, statement):
        if statement.visibility != "implicit" and (self.block_depth > 0 or self.function_depth > 0):
            self._error(statement.name, "Visibility modifiers are only valid on module-level declarations.")

    def _statement(self, statement):
        if isinstance(statement, ImportStatement):
            name = statement.module.lexeme
            if name in self._MODULES:
                module_type = TypeInfo("Module", module_name=name)
            elif self.allow_project_modules:
                module_type = self._load_project_module(name, statement.module)
            else:
                self._error(statement.module, f"Module '{name}' was not found.")
            binding = statement.alias or statement.module
            self._declare(binding, module_type)
        elif isinstance(statement, LetStatement):
            self._validate_visibility(statement)
            self._declare(statement.name, self._infer(statement.initializer))
        elif isinstance(statement, FunctionStatement):
            self._validate_visibility(statement)
            function_key = (id(self.scopes[-1]), statement.name.lexeme)
            function_type = TypeInfo(
                "Function", arity=len(statement.parameters),
                callable_name=statement.name.lexeme, function_key=function_key,
            )
            self._declare(statement.name, function_type)
            self.function_closures.append(tuple(self.scopes))
            self.return_types.append([])
            function_constraints = {parameter.lexeme: set() for parameter in statement.parameters}
            self.function_constraint_registry[function_key] = (
                statement.name.lexeme,
                tuple(parameter.lexeme for parameter in statement.parameters),
                function_constraints,
                self.scopes[-1],
            )
            self.parameter_constraints.append(function_constraints)
            self.function_key_stack.append(function_key)
            previous_return_collection = self.collect_return_types
            self.collect_return_types = True
            self.scopes.append({
                parameter.lexeme: TypeInfo("Parameter", callable_name=parameter.lexeme)
                for parameter in statement.parameters
            })
            self.function_depth += 1
            try:
                self._statement(statement.body)
                direct_returns = any(
                    isinstance(child, ReturnStatement)
                    for child in statement.body.statements
                )
                nested_returns = any(
                    _contains_nested_return(child)
                    for child in statement.body.statements
                    if not isinstance(child, ReturnStatement)
                )
                base_return_types = tuple(self.return_types[-1])
                self.function_return_registry[function_key] = (
                    statement.name.lexeme, self.scopes[-2], base_return_types,
                )
                has_deferred_calls = any(
                    key == function_key
                    for key, _expression, _scopes in self.pending_return_calls
                )
                if has_deferred_calls:
                    inferred_return = UNKNOWN
                elif nested_returns:
                    inferred_return = (
                        _union(base_return_types)
                        if _always_returns(statement.body)
                        else UNKNOWN
                    )
                elif direct_returns:
                    inferred_return = _union(base_return_types)
                else:
                    inferred_return = NULL if not base_return_types else UNKNOWN
                self.scopes[-2][statement.name.lexeme] = TypeInfo(
                    "Function", arity=len(statement.parameters),
                    callable_name=statement.name.lexeme, return_type=inferred_return,
                    parameter_constraints=tuple(frozenset(function_constraints[p.lexeme]) for p in statement.parameters),
                    function_key=function_key,
                )
            finally:
                self.function_depth -= 1
                self.scopes.pop()
                self.function_closures.pop()
                self.return_types.pop()
                self.parameter_constraints.pop()
                self.function_key_stack.pop()
                self.collect_return_types = previous_return_collection
        elif isinstance(statement, ReturnStatement):
            if not self.function_depth:
                self._error(statement.keyword, "Return statement used outside a function.")
            if _contains_call(statement.value) and self.function_key_stack:
                return_type = self._infer(statement.value)
                if self.collect_return_types:
                    if return_type != UNKNOWN and self.return_types:
                        self.return_types[-1].append(return_type)
                    self.pending_return_calls.append((
                        self.function_key_stack[-1], statement.value, tuple(self.scopes),
                    ))
            else:
                return_type = self._infer(statement.value) if statement.value is not None else NULL
                if self.collect_return_types and self.return_types:
                    self.return_types[-1].append(return_type)
        elif isinstance(statement, AssignStatement):
            self._assign(statement.name, self._infer(statement.value))
        elif isinstance(statement, IndexAssign):
            target_type = self._infer(statement.object)
            index_type = self._infer(statement.index)
            self._require_list(target_type, statement.bracket, "Indexed assignment requires a List value.")
            self._require_integer(index_type, statement.bracket)
            self._infer(statement.value)
            self._invalidate_list_element_types()
        elif isinstance(statement, PrintStatement):
            self._infer(statement.expression)
        elif isinstance(statement, ExpressionStatement):
            self._infer(statement.expression)
        elif isinstance(statement, BlockStatement):
            self.scopes.append({})
            self.block_depth += 1
            previous_collection = self.collect_return_types
            reachable = True
            try:
                for child in statement.statements:
                    self.collect_return_types = previous_collection and reachable
                    self._statement(child)
                    if reachable and _always_returns(child):
                        reachable = False
            finally:
                self.collect_return_types = previous_collection
                self.block_depth -= 1
                self.scopes.pop()
        elif isinstance(statement, IfStatement):
            self._require_boolean(self._infer(statement.condition), statement.keyword)
            self._statement(statement.then_branch)
            if statement.else_branch is not None:
                self._statement(statement.else_branch)
        elif isinstance(statement, WhileStatement):
            self._require_boolean(self._infer(statement.condition), statement.keyword)
            self._statement(statement.body)
        elif isinstance(statement, ForStatement):
            iterable_type = self._infer(statement.iterable)
            self._require_list(
                iterable_type, statement.keyword,
                "The for loop requires a List iterable.",
            )
            element_type = (
                iterable_type.element
                if iterable_type.name == "List" and iterable_type.element
                else UNKNOWN
            )
            self.scopes.append({statement.variable.lexeme: element_type})
            try:
                self._statement(statement.body)
            finally:
                self.scopes.pop()

    def _infer(self, expression):
        if isinstance(expression, Literal):
            value = expression.value
            if type(value) is bool:
                return BOOLEAN
            if type(value) is int:
                return INTEGER
            if type(value) is float:
                return FLOAT
            if type(value) is str:
                return STRING
            if value is None:
                return NULL
        elif isinstance(expression, Grouping):
            return self._infer(expression.expression)
        elif isinstance(expression, Variable):
            return self._resolve(expression.name)
        elif isinstance(expression, MemberAccess):
            module_type = self._infer(expression.object)
            if module_type.name != "Module":
                self._error(expression.name, "Qualified member access requires an imported module.")
            member_name = expression.name.lexeme
            if module_type.module_name not in self._MODULES:
                if module_type.module_members is None:
                    return UNKNOWN
                members = dict(module_type.module_members)
                if member_name not in members:
                    self._error(expression.name, f"Module '{module_type.module_name}' has no public member '{member_name}'.")
                return members[member_name]
            members = self._MODULES[module_type.module_name]
            if member_name not in members:
                self._error(expression.name, f"Module '{module_type.module_name}' has no public member '{member_name}'.")
            signature = members[member_name]
            if isinstance(signature, TypeInfo):
                return signature
            arity, return_type = signature
            qualified = f"{module_type.module_name}.{member_name}"
            return TypeInfo("Function", arity=arity, callable_name=qualified)
        elif isinstance(expression, ListLiteral):
            return TypeInfo(
                "List",
                element=_union(self._infer(item) for item in expression.elements),
            )
        elif isinstance(expression, Unary):
            operand = self._infer(expression.right)
            if expression.operator.type == TokenType.NOT:
                self._require_boolean(operand, expression.operator)
                return BOOLEAN
            self._require_numeric(operand, expression.operator)
            return operand
        elif isinstance(expression, Binary):
            return self._infer_binary(expression)
        elif isinstance(expression, Index):
            target_type = self._infer(expression.object)
            index_type = self._infer(expression.index)
            self._require_list(target_type, expression.bracket, "Indexing requires a List value.")
            self._require_integer(index_type, expression.bracket)
            if target_type.name == "List" and target_type.element:
                return target_type.element
            return UNKNOWN
        elif isinstance(expression, Call):
            return self._infer_call(expression)
        return UNKNOWN

    def _infer_binary(self, expression):
        operator = expression.operator
        left = self._infer(expression.left)
        kind = operator.type

        if kind in (TokenType.AND, TokenType.OR):
            self._require_boolean(left, operator)
            constant = self._constant_boolean(expression.left)
            if (kind == TokenType.AND and constant is False) or (
                kind == TokenType.OR and constant is True
            ):
                return BOOLEAN
            right = self._infer(expression.right)
            self._require_boolean(right, operator)
            return BOOLEAN

        right = self._infer(expression.right)
        if kind in (
            TokenType.PLUS, TokenType.MINUS, TokenType.STAR,
            TokenType.SLASH, TokenType.PERCENT,
        ):
            self._require_numeric(left, operator)
            self._require_numeric(right, operator)
            if kind == TokenType.SLASH or _contains_float(left) or _contains_float(right):
                return FLOAT
            if left.name in ("Unknown", "Parameter") or right.name in ("Unknown", "Parameter"):
                return UNKNOWN
            return INTEGER
        if kind in (
            TokenType.LESS, TokenType.LESS_EQUAL,
            TokenType.GREATER, TokenType.GREATER_EQUAL,
        ):
            self._require_numeric(left, operator, comparison=True)
            self._require_numeric(right, operator, comparison=True)
            return BOOLEAN
        if kind in (TokenType.EQUAL_EQUAL, TokenType.BANG_EQUAL):
            return BOOLEAN
        return UNKNOWN

    def _constant_boolean(self, expression):
        if isinstance(expression, Grouping):
            return self._constant_boolean(expression.expression)
        if isinstance(expression, Literal) and type(expression.value) is bool:
            return expression.value
        return None

    def _infer_call(self, expression):
        callee_type = self._infer(expression.callee)
        argument_types = [self._infer(arg) for arg in expression.arguments]
        if callee_type == UNKNOWN:
            if self.parameter_constraints and isinstance(expression.callee, Variable):
                forwarded = tuple(
                    (index, argument.callable_name)
                    for index, argument in enumerate(argument_types)
                    if argument.name == "Parameter"
                )
                if forwarded:
                    self.pending_parameter_calls.append(
                        (expression.callee.name.lexeme, forwarded, self.parameter_constraints[-1], tuple(self.scopes))
                    )
            return UNKNOWN
        if callee_type.name != "Function":
            self._error(expression.paren, "Only functions can be called.")
        if (
            self.parameter_constraints
            and isinstance(expression.callee, Variable)
            and callee_type.callable_name
            and not callee_type.callable_name.startswith(("math.", "stats."))
            and callee_type.callable_name not in ("len", "append", "sum", "mean", "min", "max")
        ):
            forwarded = tuple(
                (index, argument.callable_name)
                for index, argument in enumerate(argument_types)
                if argument.name == "Parameter"
            )
            if forwarded:
                self.pending_parameter_calls.append(
                    (callee_type.function_key, forwarded, self.parameter_constraints[-1], tuple(self.scopes))
                )
        if callee_type.arity is not None and len(argument_types) != callee_type.arity:
            self._error(
                expression.paren,
                f"Function '{callee_type.callable_name}' expects "
                f"{callee_type.arity} argument(s), got {len(argument_types)}.",
            )

        name = callee_type.callable_name
        if name and name.startswith("math."):
            self._require_numeric(argument_types[0], expression.paren)
            if name == "math.pow":
                self._require_numeric(argument_types[1], expression.paren)
            return {"math.sqrt": FLOAT, "math.abs": argument_types[0], "math.floor": INTEGER, "math.ceil": INTEGER, "math.sin": FLOAT, "math.cos": FLOAT, "math.log": FLOAT, "math.pow": FLOAT}[name]
        if name and name.startswith("stats."):
            self._require_list(argument_types[0], expression.paren, f"{name}() expects a List value.")
            list_type = argument_types[0]
            if list_type.name == "List" and list_type.element and not _contains_numeric(list_type.element):
                self._error(expression.paren, f"{name}() requires a List containing only numeric values.")
            return {"stats.mean": FLOAT, "stats.median": UNKNOWN, "stats.variance": FLOAT, "stats.standard_deviation": FLOAT}[name]
        if name == "len":
            self._require_list(argument_types[0], expression.paren, "len() expects a List value.")
            return INTEGER
        if name == "append":
            self._require_list(
                argument_types[0], expression.paren,
                "append() expects its first argument to be a List value.",
            )
            # Mutation can invalidate element-type assumptions for aliases.
            self._invalidate_list_element_types()
            return NULL
        if name in ("sum", "mean", "min", "max"):
            self._require_list(
                argument_types[0], expression.paren,
                f"{name}() expects a List value.",
            )
            list_type = argument_types[0]
            if list_type.name == "List" and list_type.element and not _contains_numeric(list_type.element):
                self._error(
                    expression.paren,
                    f"{name}() requires a List containing only numeric values.",
                )
            if name == "mean":
                return FLOAT
            if name == "sum" and list_type.name == "List" and list_type.element:
                return FLOAT if _contains_float(list_type.element) else INTEGER
            if list_type.name == "List" and list_type.element:
                return list_type.element
            return UNKNOWN
        if callee_type.function_key in self.function_constraint_registry:
            self.pending_parameter_validations.append((callee_type.function_key, tuple(argument_types), expression.paren))
        if callee_type.parameter_constraints is not None:
            for argument_type, constraints in zip(argument_types, callee_type.parameter_constraints):
                if argument_type.name == "Parameter":
                    # A caller parameter forwarded to a constrained callee
                    # inherits that requirement. This propagates contracts
                    # through known call edges without specializing call sites.
                    for constraint in constraints:
                        self._record_parameter_constraint(argument_type, constraint)
                else:
                    self._validate_parameter_argument(argument_type, constraints, expression.paren, name)
        if callee_type.return_type is not None:
            return callee_type.return_type
        return UNKNOWN

    def _load_project_module(self, name, token):
        if self.source_path is None:
            self._error(token, f"Project module '{name}' requires a source file path.")
        if not name.isidentifier() or "." in name:
            self._error(token, f"Invalid project module name '{name}'.")
        root = self.source_path.parent.resolve()
        candidates = (root / f"{name}.nyx", root / name / "__init__.nyx")
        module_path = None
        for candidate in candidates:
            resolved = candidate.resolve()
            try:
                resolved.relative_to(root)
            except ValueError:
                continue
            if resolved.is_file():
                module_path = resolved
                break
        if module_path is None:
            self._error(token, f"Project module '{name}' was not found.")
        cache_key = str(module_path)
        if cache_key in self.module_cache:
            return TypeInfo("Module", module_name=name, module_members=self.module_cache[cache_key])
        if cache_key in self.loading_modules:
            return TypeInfo("Module", module_name=name, module_members=None)
        self.loading_modules.add(cache_key)
        try:
            source = module_path.read_text(encoding="utf-8-sig")
            statements = Parser(Lexer(source).scan_tokens()).parse()
            analyzer = SemanticAnalyzer(
                allow_project_modules=True, source_path=module_path,
                module_cache=self.module_cache, loading_modules=self.loading_modules,
            )
            analyzer.analyze(statements)
            private_names = {
                statement.name.lexeme
                for statement in statements
                if isinstance(statement, (LetStatement, FunctionStatement))
                and statement.visibility == "private"
            }
            members = tuple(
                (member_name, member_type)
                for member_name, member_type in analyzer.scopes[0].items()
                if member_name not in private_names
            )
            self.module_cache[cache_key] = members
            return TypeInfo("Module", module_name=name, module_members=members)
        except (OSError, UnicodeError) as exc:
            self._error(token, f"Could not inspect project module '{name}': {exc}")
        finally:
            self.loading_modules.discard(cache_key)

    def _propagate_function_return_types(self):
        """Resolve deferred call-containing return expressions after declarations."""
        if not self.pending_return_calls:
            return
        resolved = {}
        limit = max(1, len(self.function_return_registry) * 4)
        for _ in range(limit):
            changed = False
            for entry_index, (_function_key, expression, scopes) in enumerate(self.pending_return_calls):
                previous_scopes = self.scopes
                previous_parameter_constraints = self.parameter_constraints
                previous_function_depth = self.function_depth
                try:
                    self.scopes = list(scopes)
                    self.parameter_constraints = []
                    self.function_depth = 0
                    return_type = self._infer(expression)
                finally:
                    self.scopes = previous_scopes
                    self.parameter_constraints = previous_parameter_constraints
                    self.function_depth = previous_function_depth
                if return_type != UNKNOWN and resolved.get(entry_index) != return_type:
                    resolved[entry_index] = return_type
                    changed = True

            # Publish only complete return sets; unresolved expressions keep Unknown.
            for function_key, (function_name, scope, base_types) in self.function_return_registry.items():
                entries = [
                    index for index, (key, _expression, _scopes)
                    in enumerate(self.pending_return_calls) if key == function_key
                ]
                if entries and not all(index in resolved for index in entries):
                    continue
                call_types = [resolved[index] for index in entries]
                inferred = _union((*base_types, *call_types)) if base_types or call_types else UNKNOWN
                current = scope.get(function_name)
                if current is not None and current.function_key == function_key and current.return_type != inferred:
                    scope[function_name] = TypeInfo(
                        "Function", arity=current.arity, callable_name=current.callable_name,
                        return_type=inferred, parameter_constraints=current.parameter_constraints,
                        function_key=function_key,
                    )
                    changed = True
            if not changed:
                break

        for function_key, (function_name, scope, base_types) in self.function_return_registry.items():
            current = scope.get(function_name)
            if current is None or current.function_key != function_key:
                continue
            entries = [
                index for index, (key, _expression, _scopes)
                in enumerate(self.pending_return_calls) if key == function_key
            ]
            if entries and not all(index in resolved for index in entries):
                inferred = UNKNOWN
            else:
                call_types = [resolved[index] for index in entries]
                inferred = _union((*base_types, *call_types)) if base_types or call_types else current.return_type
            scope[function_name] = TypeInfo(
                "Function", arity=current.arity, callable_name=current.callable_name,
                return_type=inferred, parameter_constraints=current.parameter_constraints,
                function_key=function_key,
            )
    def _propagate_parameter_constraints(self):
        """Solve known parameter-contract call edges to a bounded fixed point."""
        if not self.pending_parameter_calls or not self.function_constraint_registry:
            return
        limit = max(1, len(self.function_constraint_registry) * 4)
        for _ in range(limit):
            changed = False
            for callee_name, forwarded, caller_constraints, call_scopes in self.pending_parameter_calls:
                target_key = callee_name if isinstance(callee_name, tuple) else None
                if target_key is None:
                    for scope in reversed(call_scopes):
                        candidate = scope.get(callee_name)
                        if candidate is not None and candidate.function_key is not None:
                            target_key = candidate.function_key
                            break
                target = self.function_constraint_registry.get(target_key)
                if target is None:
                    continue
                _function_name, parameter_names, target_constraints, _scope = target
                for index, caller_parameter in forwarded:
                    if index >= len(parameter_names) or caller_parameter not in caller_constraints:
                        continue
                    inherited = target_constraints[parameter_names[index]]
                    before = len(caller_constraints[caller_parameter])
                    caller_constraints[caller_parameter].update(inherited)
                    changed = changed or len(caller_constraints[caller_parameter]) != before
            if not changed:
                break
        # Validate call sites after all forward and recursive contracts converge.
        for function_key, argument_types, token in self.pending_parameter_validations:
            target = self.function_constraint_registry.get(function_key)
            if target is None:
                continue
            function_name, parameter_names, constraints, _scope = target
            for argument_type, parameter_name in zip(argument_types, parameter_names):
                if argument_type.name == "Parameter":
                    continue
                self._validate_parameter_argument(
                    argument_type, constraints[parameter_name], token, function_name
                )
        # Publish the converged contracts back into the function symbols.
        for function_key, (function_name, parameter_names, constraints, scope) in self.function_constraint_registry.items():
            current = scope.get(function_name)
            if current is None or current.name != "Function" or current.function_key != function_key:
                continue
            scope[function_name] = TypeInfo(
                "Function", arity=current.arity, callable_name=current.callable_name,
                return_type=current.return_type,
                parameter_constraints=tuple(
                    frozenset(constraints[name]) for name in parameter_names
                ),
                function_key=function_key,
            )

    def _record_parameter_constraint(self, type_info, constraint):
        if type_info.name == "Parameter" and self.parameter_constraints:
            constraints = self.parameter_constraints[-1]
            if type_info.callable_name in constraints:
                constraints[type_info.callable_name].add(constraint)

    def _validate_parameter_argument(self, type_info, constraints, token, function_name):
        checks = {
            "numeric": type_info.name in ("Unknown", "Parameter") or _is_numeric(type_info),
            "boolean": type_info in (BOOLEAN, UNKNOWN) or type_info.name == "Parameter",
            "integer": type_info in (INTEGER, UNKNOWN) or type_info.name == "Parameter",
            "list": type_info.name in ("Unknown", "Parameter", "List"),
        }
        labels = {"numeric": "numeric", "boolean": "boolean", "integer": "Integer", "list": "List"}
        for constraint in constraints:
            if not checks[constraint]:
                self._error(token, f"Function '{function_name}' argument violates inferred {labels[constraint]} parameter constraint.")

    def _require_numeric(self, type_info, token, comparison=False):
        self._record_parameter_constraint(type_info, "numeric")
        if type_info not in (UNKNOWN,) and type_info.name != "Parameter" and not _is_numeric(type_info):
            message = (
                "Comparison operators require numeric operands."
                if comparison else
                "Arithmetic operators require numeric operands."
            )
            self._error(token, message)

    def _require_boolean(self, type_info, token):
        self._record_parameter_constraint(type_info, "boolean")
        if type_info not in (BOOLEAN, UNKNOWN) and type_info.name != "Parameter":
            self._error(
                token,
                "Conditions and logical operators require boolean operands.",
            )

    def _require_integer(self, type_info, token):
        self._record_parameter_constraint(type_info, "integer")
        if type_info not in (INTEGER, UNKNOWN) and type_info.name != "Parameter":
            self._error(token, "List indices must be Integer values.")

    def _require_list(self, type_info, token, message):
        self._record_parameter_constraint(type_info, "list")
        if type_info not in (UNKNOWN,) and type_info.name not in ("List", "Parameter"):
            self._error(token, message)

    def _invalidate_list_element_types(self):
        # Without alias analysis, any list mutation makes static element
        # assumptions unsafe. Runtime validation remains authoritative.
        for scope in self.scopes:
            for name, type_info in tuple(scope.items()):
                if type_info.name == "List":
                    scope[name] = LIST_UNKNOWN
