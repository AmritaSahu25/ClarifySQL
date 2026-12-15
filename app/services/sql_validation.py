"""Fail-closed validation of a bounded PostgreSQL reporting subset."""
from dataclasses import dataclass, field
from enum import StrEnum
import re

from sqlglot import ErrorLevel, exp, parse, tokenize
from sqlglot.errors import SqlglotError
from sqlglot.tokens import TokenType

from app.db.schema_extractor import SchemaExtractionError
from app.services.schema_context import load_schema_metadata


class RejectionReason(StrEnum):
    INVALID_SQL = "invalid_sql"
    STATEMENT_COUNT = "statement_count"
    UNSUPPORTED_SYNTAX = "unsupported_syntax"
    DISALLOWED_RELATION = "disallowed_relation"
    DISALLOWED_COLUMN = "disallowed_column"
    DISALLOWED_FUNCTION = "disallowed_function"
    POLICY_UNAVAILABLE = "policy_unavailable"


class SQLValidationError(ValueError):
    """Report a stable reason without including the submitted query."""

    def __init__(self, reason: RejectionReason, *, node_type: str | None = None):
        self.reason = reason
        self.node_type = node_type
        super().__init__(reason.value)


@dataclass(frozen=True)
class ValidatedQuery:
    """Canonical query and bound values for review. No connection is opened."""

    sql: str = field(repr=False)
    parameters: tuple[str, ...] = field(repr=False)
    relations: tuple[str, ...]


_NODE_ARGS = {
    exp.Select: {"expressions", "from_", "joins", "where", "group", "having", "order", "limit", "distinct", "with_"},
    exp.With: {"expressions"},
    exp.Is: {"this", "expression", "negate"},
    exp.CTE: {"this", "alias"},
    exp.Exists: {"this"},
    exp.Subquery: {"this"},
    exp.Between: {"this", "low", "high"},
    exp.Tuple: {"expressions"},
    exp.Collate: {"this", "expression"},
    exp.Round: {"this", "decimals"},
    exp.Cast: {"this", "to"},
    exp.DataType: {"this"},
    exp.TimestampTrunc: {"this", "unit"},
    exp.Var: {"this"},
    exp.AtTimeZone: {"this", "zone"},
    exp.Window: {"this", "order", "over"},
    exp.DenseRank: set(),
    exp.From: {"this"},
    exp.Join: {"this", "on", "using", "side", "kind"},
    exp.Table: {"this", "db", "alias"},
    exp.TableAlias: {"this"},
    exp.Column: {"this", "table"},
    exp.Identifier: {"this"},
    exp.Alias: {"this", "alias"},
    exp.Where: {"this"},
    exp.Group: {"expressions"},
    exp.Having: {"this"},
    exp.Order: {"expressions"},
    exp.Ordered: {"this", "desc", "nulls_first"},
    exp.Limit: {"expression"},
    exp.Distinct: {"expressions"},
    exp.Literal: {"this", "is_string"},
    exp.Boolean: {"this"},
    exp.Null: set(),
    exp.Star: set(),
    exp.Paren: {"this"},
    exp.Not: {"this"},
    exp.Neg: {"this"},
    exp.Count: {"this", "big_int"},
    exp.Sum: {"this"},
    exp.Avg: {"this"},
    exp.Min: {"this"},
    exp.Max: {"this"},
    exp.Coalesce: {"this", "expressions"},
}
for _binary in (exp.EQ, exp.NEQ, exp.GT, exp.GTE, exp.LT, exp.LTE, exp.And, exp.Or,
                exp.Add, exp.Sub, exp.Mul):
    _NODE_ARGS[_binary] = {"this", "expression"}

_IDENTIFIER = re.compile(r"[a-z_][a-z_0-9]{0,62}")
_MAX_SQL_LENGTH = 16_384
_MAX_NODES = 512


def _nodes(tree: exp.Select) -> None:
    for index, node in enumerate(tree.walk()):
        try:
            _check_node(index, node)
        except SQLValidationError as error:
            # Record only a parser class, never the submitted text or identifiers.
            error.node_type = type(node).__name__
            raise


def _check_node(index: int, node: exp.Expression) -> None:
    _require(index < _MAX_NODES)
    # The sole quoted identifier allowed is the fixed sorting collation.
    if isinstance(node, exp.Identifier) and isinstance(node.parent, exp.Collate) and node.arg_key == "expression":
        if node.name == "C" and node.quoted:
            return
        raise SQLValidationError(RejectionReason.UNSUPPORTED_SYNTAX)
    allowed = _NODE_ARGS.get(type(node))
    active_args = {name for name, value in node.args.items() if value not in (None, False, [])}
    if allowed is None and isinstance(node, exp.Func):
        raise SQLValidationError(RejectionReason.DISALLOWED_FUNCTION)
    if allowed is None or not active_args <= allowed:
        raise SQLValidationError(RejectionReason.UNSUPPORTED_SYNTAX)
    if isinstance(node, exp.Identifier) and not _IDENTIFIER.fullmatch(node.name):
        raise SQLValidationError(RejectionReason.UNSUPPORTED_SYNTAX)
    if isinstance(node, exp.Star) and not isinstance(node.parent, exp.Count):
        raise SQLValidationError(RejectionReason.DISALLOWED_COLUMN)
    _check_reporting_node(node)
    if isinstance(node, exp.Join):
        _require(node.side in ("", "LEFT") and node.kind in ("", "INNER", "OUTER"))
        _require(bool(node.args.get("on")) != bool(node.args.get("using")))
    if isinstance(node, exp.Limit):
        value = node.expression
        if not isinstance(value, exp.Literal) or not value.is_int or not re.fullmatch(r"[0-9]{1,5}", value.this) or int(value.this) > 10_000:
            raise SQLValidationError(RejectionReason.UNSUPPORTED_SYNTAX)


def _require(condition: bool) -> None:
    if not condition:
        raise SQLValidationError(RejectionReason.UNSUPPORTED_SYNTAX)


def _check_reporting_node(node: exp.Expression) -> None:
    if isinstance(node, exp.Table):
        _require(isinstance(node.parent, (exp.From, exp.Join)) and node.arg_key == "this")
    elif isinstance(node, exp.Select) and node.parent is not None:
        _require(isinstance(node.parent, (exp.Exists, exp.CTE, exp.Subquery)) and node.arg_key == "this")
    elif isinstance(node, exp.Is) and node.args.get("negate"):
        _require(type(node.expression) is exp.Null)
    elif isinstance(node, exp.With):
        _require(node.parent.parent is None and 1 <= len(node.expressions) <= 2)
    elif isinstance(node, exp.CTE):
        _require(type(node.this) is exp.Select and bool(node.alias))
    elif isinstance(node, exp.Exists):
        _require(type(node.this) is exp.Select and node.this.expressions == [exp.Literal.number(1)])
    elif isinstance(node, exp.Subquery):
        _require(isinstance(node.parent, (exp.GT, exp.GTE, exp.LT, exp.LTE, exp.EQ, exp.NEQ)))
        _require(type(node.this) is exp.Select and len(node.this.expressions) == 1)
        _require(isinstance(node.this.expressions[0], exp.Avg) and not node.this.args.get("group"))
    elif isinstance(node, exp.Tuple):
        _require(isinstance(node.parent, (exp.LT, exp.GT)) and len(node.expressions) == 2)
        _require(all(isinstance(item, exp.Column) for item in node.expressions))
        _require(all(isinstance(item, exp.Tuple) for item in (node.parent.this, node.parent.expression)))
    elif isinstance(node, exp.Collate):
        _require(isinstance(node.parent, exp.Ordered) and isinstance(node.expression, exp.Identifier))
    elif isinstance(node, exp.Round):
        scale = node.args.get("decimals")
        _require(isinstance(scale, exp.Literal) and scale.is_int and scale.this in {"0", "1", "2", "3", "4"})
    elif isinstance(node, exp.DataType):
        _require(isinstance(node.parent, exp.Cast))
        _require(node.this in (exp.DataType.Type.DATE, exp.DataType.Type.DECIMAL, exp.DataType.Type.TIMESTAMPTZ))
    elif isinstance(node, exp.TimestampTrunc):
        _require(isinstance(node.args.get("unit"), exp.Var))
    elif isinstance(node, exp.Var):
        _require(isinstance(node.parent, exp.TimestampTrunc) and node.name in {"DAY", "WEEK", "MONTH", "YEAR"})
    elif isinstance(node, exp.AtTimeZone):
        _require(node.args.get("zone") == exp.Literal.string("Asia/Kolkata"))
    elif isinstance(node, exp.Window):
        _require(type(node.this) is exp.DenseRank and bool(node.args.get("order")) and node.args.get("over") == "OVER")
    elif isinstance(node, exp.DenseRank):
        _require(isinstance(node.parent, exp.Window))


def _validate_relations_and_columns(tree: exp.Select) -> tuple[str, ...]:
    tables = load_schema_metadata()["tables"]
    relations: set[str] = set()
    ctes: dict[str, set[str]] = {}

    def check_scope(query: exp.Select, outer: dict[str, set[str]], depth: int) -> None:
        _require(depth <= 2)
        source = query.args.get("from_")
        if not source:
            raise SQLValidationError(RejectionReason.DISALLOWED_RELATION)
        sources: dict[str, set[str]] = {}
        for item in [source, *query.args.get("joins", [])]:
            relation = item.this
            _require(type(relation) is exp.Table and type(relation.this) is exp.Identifier)
            alias = relation.alias_or_name
            if alias in sources or alias in outer:
                raise SQLValidationError(RejectionReason.DISALLOWED_RELATION)
            if relation.db == "public" and relation.name in tables:
                relations.add(relation.name)
                names = {column["name"] for column in tables[relation.name]["columns"]}
            elif not relation.db and relation.name in ctes:
                names = ctes[relation.name]
            else:
                raise SQLValidationError(RejectionReason.DISALLOWED_RELATION)
            using = item.args.get("using") or []
            if len({key.name for key in using}) != len(using):
                raise SQLValidationError(RejectionReason.DISALLOWED_COLUMN)
            for key in using:
                if key.name not in names or sum(key.name in cols for cols in sources.values()) != 1:
                    raise SQLValidationError(RejectionReason.DISALLOWED_COLUMN)
            sources[alias] = names

        aliases = {p.alias for p in query.expressions if isinstance(p, exp.Alias)}
        visible = outer | sources
        # Descend into each child SELECT separately. Outer references must be qualified.
        for node in query.walk(prune=lambda n: isinstance(n, (exp.With, exp.Exists, exp.Subquery))):
            if isinstance(node, (exp.Exists, exp.Subquery)):
                check_scope(node.this, visible if isinstance(node, exp.Exists) else {}, depth + 1)
            elif isinstance(node, exp.Column):
                if node.table:
                    present = node.name in visible.get(node.table, set())
                else:
                    matches = sum(node.name in names for names in sources.values())
                    direct_alias = isinstance(node.parent, exp.Group) or (
                        isinstance(node.parent, exp.Ordered) and node.parent.parent.parent is query
                    )
                    present = matches == 1 or (direct_alias and node.name in aliases)
                if not present:
                    raise SQLValidationError(RejectionReason.DISALLOWED_COLUMN)

    # Register each output only after validating its source. Self and forward
    # references therefore cannot resolve as local tables.
    clause = tree.args.get("with_")
    for cte in clause.expressions if clause else ():
        if cte.alias in ctes:
            raise SQLValidationError(RejectionReason.DISALLOWED_RELATION)
        check_scope(cte.this, {}, 0)
        outputs = {p.alias or (p.name if type(p) is exp.Column else "") for p in cte.this.expressions}
        if "" in outputs or len(outputs) != len(cte.this.expressions):
            raise SQLValidationError(RejectionReason.DISALLOWED_COLUMN)
        ctes[cte.alias] = outputs
    check_scope(tree, {}, 0)
    return tuple(sorted(relations))


def validate_sql(sql: str, *, row_limit: int | None = None) -> ValidatedQuery:
    """Parse a single SELECT and return canonical text with bound string literals."""
    if not sql.strip() or len(sql) > _MAX_SQL_LENGTH or "\x00" in sql:
        raise SQLValidationError(RejectionReason.INVALID_SQL)

    try:
        tokens = tokenize(sql, read="postgres")
        if not tokens:
            raise SQLValidationError(RejectionReason.INVALID_SQL)
        if tokens[0].token_type not in (TokenType.SELECT, TokenType.WITH):
            raise SQLValidationError(RejectionReason.UNSUPPORTED_SYNTAX)
        statements = parse(sql, read="postgres", error_level=ErrorLevel.RAISE, error_message_context=0)
        if len(statements) != 1:
            raise SQLValidationError(RejectionReason.STATEMENT_COUNT)
        tree = statements[0]
        if type(tree) is not exp.Select:
            raise SQLValidationError(RejectionReason.UNSUPPORTED_SYNTAX)
        _nodes(tree)
        relations = _validate_relations_and_columns(tree)
        if row_limit is not None:
            if type(row_limit) is not int or not 1 <= row_limit <= 10_000:
                raise ValueError("Invalid policy row limit.")
            limit = tree.args.get("limit")
            if limit is None or int(limit.expression.this) > row_limit:
                tree.limit(row_limit, copy=False)

        # The generator emits placeholders in SQL order, which can differ from AST order.
        # Named values preserve the association regardless of clause traversal order.
        parameters: dict[str, str] = {}
        for literal in list(tree.find_all(exp.Literal)):
            if literal.is_string:
                name = f"value_{len(parameters)}"
                parameters[name] = literal.this
                literal.replace(exp.Placeholder(this=name))
        canonical = tree.sql(dialect="postgres", comments=False, unsupported_level=ErrorLevel.RAISE)

        positional_parameters: list[str] = []

        def bind(match: re.Match[str]) -> str:
            positional_parameters.append(parameters[match[1]])
            return "%s"

        positional_sql = re.sub(r"%\((value_[0-9]+)\)s", bind, canonical)
        return ValidatedQuery(positional_sql, tuple(positional_parameters), relations)
    except SchemaExtractionError:
        raise SQLValidationError(RejectionReason.POLICY_UNAVAILABLE) from None
    except (SqlglotError, RecursionError, OverflowError):
        raise SQLValidationError(RejectionReason.INVALID_SQL) from None
