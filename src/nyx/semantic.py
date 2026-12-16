"""Static semantic analysis and conservative type inference for NYX 0.8."""
from dataclasses import dataclass
from pathlib import Path

from .lexer import Lexer
from .parser import Parser

from .ast_nodes import (
    AssignStatement, Binary, BlockStatement, Call, ExpressionStatement,
    ExternalModuleStatement, ForStatement, FunctionStatement, Grouping, IfStatement, ImportStatement, Index,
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
    parameter_index: int | None = None
    parameter_constraints: tuple[tuple[int, str], ...] = ()\n    parameter_types: tuple[str, ...] = ()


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

    # Native call signatures are explicit semantic contracts. Constraints use
    # the same vocabulary inferred for user-defined function parameters.
    _BUILTINS = {
        "len": TypeInfo("Function", arity=1, callable_name="len",
                        return_type=INTEGER, parameter_constraints=((0, "List"),)),
        "append": TypeInfo("Function", arity=2, callable_name="append",
                           return_type=NULL, parameter_constraints=((0, "List"),)),
        "sum": TypeInfo("Function", arity=1, callable_name="sum",
                        parameter_constraints=((0, "NumericList"),)),
        "mean": TypeInfo("Function", arity=1, callable_name="mean",
                         return_type=FLOAT, parameter_constraints=((0, "NumericList"),)),
        "min": TypeInfo("Function", arity=1, callable_name="min",
                        parameter_constraints=((0, "NumericList"),)),
        "max": TypeInfo("Function", arity=1, callable_name="max",
                        parameter_constraints=((0, "NumericList"),)),
    }

    _MODULES = {
        "math": {
            "pi": FLOAT,
            "e": FLOAT,
            "sqrt": TypeInfo("Function", arity=1, callable_name="math.sqrt",
                             return_type=FLOAT, parameter_constraints=((0, "Numeric"),)),
            "abs": TypeInfo("Function", arity=1, callable_name="math.abs",
                            parameter_constraints=((0, "Numeric"),)),
            "floor": TypeInfo("Function", arity=1, callable_name="math.floor",
                              return_type=INTEGER, parameter_constraints=((0, "Numeric"),)),
            "ceil": TypeInfo("Function", arity=1, callable_name="math.ceil",
                             return_type=INTEGER, parameter_constraints=((0, "Numeric"),)),
            "sin": TypeInfo("Function", arity=1, callable_name="math.sin",
                            return_type=FLOAT, parameter_constraints=((0, "Numeric"),)),
            "cos": TypeInfo("Function", arity=1, callable_name="math.cos",
                            return_type=FLOAT, parameter_constraints=((0, "Numeric"),)),
            "log": TypeInfo("Function", arity=1, callable_name="math.log",
                            return_type=FLOAT, parameter_constraints=((0, "Numeric"),)),
            "pow": TypeInfo("Function", arity=2, callable_name="math.pow",
                            return_type=FLOAT,
                            parameter_constraints=((0, "Numeric"), (1, "Numeric"))),
        },
        "stats": {
            "mean": TypeInfo("Function", arity=1, callable_name="stats.mean",
                             return_type=FLOAT, parameter_constraints=((0, "NumericList"),)),
            "median": TypeInfo("Function", arity=1, callable_name="stats.median",
                               parameter_constraints=((0, "NumericList"),)),
            "variance": TypeInfo("Function", arity=1, callable_name="stats.variance",
                                 return_type=FLOAT, parameter_constraints=((0, "NumericList"),)),
            "standard_deviation": TypeInfo("Function", arity=1, callable_name="stats.standard_deviation",
                                            return_type=FLOAT, parameter_constraints=((0, "NumericList"),)),
        },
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
        self.pending_names = []
        self.function_constraints = []

    def analyze(self, statements):
        for statement in statements:
            self._statement(statement)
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

    def _statement(self, statement):
        if isinstance(statement, ExternalModuleStatement):
            module_name = statement.name.lexeme
            if module_name in self._MODULES:
                self._error(statement.name, f"External module '{module_name}' conflicts with a standard module.")
            members = []
            supported_types = {"Numeric", "Integer", "Float", "String", "Boolean", "List", "Any", "Null"}
            for contract in statement.functions:
                parameter_types = tuple(token.lexeme for _, token in contract.parameters)
                return_name = contract.return_type.lexeme
                unknown = next((value for value in (*parameter_types, return_name) if value not in supported_types), None)
                if unknown is not None:
                    self._error(contract.return_type, f"Unsupported external contract type '{unknown}'.")
                constraints = tuple((index, value) for index, value in enumerate(parameter_types)
                                    if value in {"Numeric", "Integer", "Boolean", "List"})
                return_type = {
                    "Numeric": TypeInfo("Numeric"), "Integer": INTEGER, "Float": FLOAT,
                    "String": STRING, "Boolean": BOOLEAN, "List": LIST_UNKNOWN,
                    "Null": NULL, "Any": UNKNOWN,
                }[return_name]
                members.append((contract.name.lexeme, TypeInfo(
                    "Function", arity=len(contract.parameters),
                    callable_name=f"{module_name}.{contract.name.lexeme}",
                    return_type=return_type, parameter_constraints=constraints,
                    parameter_types=parameter_types,
                )))
            self._declare(statement.name, TypeInfo(
                "Module", module_name=module_name, module_members=tuple(members)
            ))
        elif isinstance(statement, ImportStatement):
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
            self._declare(statement.name, self._infer(statement.initializer))
        elif isinstance(statement, FunctionStatement):
            function_type = TypeInfo("Function", arity=len(statement.parameters),
                                     callable_name=statement.name.lexeme)
            self._declare(statement.name, function_type)
            self.function_closures.append(tuple(self.scopes))
            self.return_types.append([])
            self.function_constraints.append(set())
            self.scopes.append({
                parameter.lexeme: TypeInfo("Parameter", parameter_index=index)
                for index, parameter in enumerate(statement.parameters)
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
                if nested_returns:
                    inferred_return = UNKNOWN
                elif direct_returns:
                    inferred_return = _union(self.return_types[-1])
                else:
                    inferred_return = NULL if not self.return_types[-1] else UNKNOWN
                self.scopes[-2][statement.name.lexeme] = TypeInfo(
                    "Function", arity=len(statement.parameters),
                    callable_name=statement.name.lexeme, return_type=inferred_return,
                    parameter_constraints=tuple(sorted(self.function_constraints[-1])),
                )
            finally:
                self.function_depth -= 1
                self.scopes.pop()
                self.function_closures.pop()
                self.return_types.pop()
                self.function_constraints.pop()
        elif isinstance(statement, ReturnStatement):
            if not self.function_depth:
                self._error(statement.keyword, "Return statement used outside a function.")
            return_type = self._infer(statement.value) if statement.value is not None else NULL
            if self.return_types:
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
            try:
                for child in statement.statements:
                    self._statement(child)
            finally:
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
            return members[member_name]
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
            if left in (UNKNOWN,) or right in (UNKNOWN,) or left.name == "Parameter" or right.name == "Parameter":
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
            return UNKNOWN
        if callee_type.name != "Function":
            self._error(expression.paren, "Only functions can be called.")
        if callee_type.arity is not None and len(argument_types) != callee_type.arity:
            self._error(
                expression.paren,
                f"Function '{callee_type.callable_name}' expects "
                f"{callee_type.arity} argument(s), got {len(argument_types)}.",
            )

        name = callee_type.callable_name
        if callee_type.parameter_types:
            for index, expected in enumerate(callee_type.parameter_types):
                actual = argument_types[index]
                if expected == "Numeric":
                    self._require_numeric(actual, expression.paren)
                elif expected == "Integer":
                    self._require_integer(actual, expression.paren)
                elif expected == "Boolean":
                    self._require_boolean(actual, expression.paren)
                elif expected == "List":
                    self._require_list(actual, expression.paren, f"External function '{name}' expects a List argument.")
                elif expected == "String" and actual not in (STRING, UNKNOWN):
                    self._error(expression.paren, f"External function '{name}' expects String argument {index + 1}.")
                elif expected == "Float" and actual not in (FLOAT, UNKNOWN):
                    self._error(expression.paren, f"External function '{name}' expects Float argument {index + 1}.")
                elif expected == "Null" and actual not in (NULL, UNKNOWN):
                    self._error(expression.paren, f"External function '{name}' expects Null argument {index + 1}.")

        for parameter_index, constraint in callee_type.parameter_constraints:
            argument_type = argument_types[parameter_index]
            if constraint == "Numeric":
                self._require_numeric(argument_type, expression.paren)
            elif constraint == "Boolean":
                self._require_boolean(argument_type, expression.paren)
            elif constraint == "Integer":
                self._require_integer(argument_type, expression.paren)
            elif constraint == "List":
                if name == "len":
                    message = "len() expects a List value."
                elif name == "append":
                    message = "append() expects its first argument to be a List value."
                elif name and name.startswith("stats."):
                    message = f"{name}() expects a List value."
                elif name in ("sum", "mean", "min", "max"):
                    message = f"{name}() expects a List value."
                else:
                    message = f"Function '{name}' expects a List argument."
                self._require_list(argument_type, expression.paren, message)
            elif constraint == "NumericList":
                self._require_list(
                    argument_type, expression.paren,
                    f"{name}() expects a List value.",
                )
                if (
                    argument_type.name == "List"
                    and argument_type.element
                    and not _contains_numeric(argument_type.element)
                ):
                    self._error(
                        expression.paren,
                        f"Function '{name}' requires a List containing only numeric values.",
                    )

        if name == "append":
            # Mutation can invalidate element-type assumptions for aliases.
            self._invalidate_list_element_types()
        if name == "sum":
            list_type = argument_types[0]
            if list_type.name == "List" and list_type.element:
                return FLOAT if _contains_float(list_type.element) else INTEGER
            return UNKNOWN
        if name in ("min", "max"):
            list_type = argument_types[0]
            return list_type.element if list_type.name == "List" and list_type.element else UNKNOWN
        if name == "math.abs":
            return argument_types[0]
        if callee_type.return_type is not None:
            if callee_type.return_type.name == "Parameter":
                index = callee_type.return_type.parameter_index
                return argument_types[index] if index is not None else UNKNOWN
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
            members = tuple((member, info) for member, info in analyzer.scopes[0].items() if not member.startswith("_"))
            self.module_cache[cache_key] = members
            return TypeInfo("Module", module_name=name, module_members=members)
        except (OSError, UnicodeError) as exc:
            self._error(token, f"Could not inspect project module '{name}': {exc}")
        finally:
            self.loading_modules.discard(cache_key)

    def _record_parameter_constraint(self, type_info, constraint):
        if type_info.name == "Parameter" and type_info.parameter_index is not None and self.function_constraints:
            self.function_constraints[-1].add((type_info.parameter_index, constraint))

    def _require_numeric(self, type_info, token, comparison=False):
        if type_info.name == "Parameter":
            self._record_parameter_constraint(type_info, "Numeric")
            return
        if type_info != UNKNOWN and not _is_numeric(type_info):
            message = (
                "Comparison operators require numeric operands."
                if comparison else
                "Arithmetic operators require numeric operands."
            )
            self._error(token, message)

    def _require_boolean(self, type_info, token):
        if type_info.name == "Parameter":
            self._record_parameter_constraint(type_info, "Boolean")
            return
        if type_info not in (BOOLEAN, UNKNOWN):
            self._error(
                token,
                "Conditions and logical operators require boolean operands.",
            )

    def _require_integer(self, type_info, token):
        if type_info.name == "Parameter":
            self._record_parameter_constraint(type_info, "Integer")
            return
        if type_info not in (INTEGER, UNKNOWN):
            self._error(token, "List indices must be Integer values.")

    def _require_list(self, type_info, token, message):
        if type_info.name == "Parameter":
            self._record_parameter_constraint(type_info, "List")
            return
        if type_info not in (UNKNOWN,) and type_info.name != "List":
            self._error(token, message)

    def _invalidate_list_element_types(self):
        # Without alias analysis, any list mutation makes static element
        # assumptions unsafe. Runtime validation remains authoritative.
        for scope in self.scopes:
            for name, type_info in tuple(scope.items()):
                if type_info.name == "List":
                    scope[name] = LIST_UNKNOWN
