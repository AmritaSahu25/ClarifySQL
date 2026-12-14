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

    def __init__(self, reason: RejectionReason):
        self.reason = reason
        super().__init__(reason.value)


@dataclass(frozen=True)
class ValidatedQuery:
    """Canonical query and bound values for review. No connection is opened."""

    sql: str = field(repr=False)
    parameters: tuple[str, ...] = field(repr=False)
    relations: tuple[str, ...]


_NODE_ARGS = {
    exp.Select: {"expressions", "from_", "joins", "where", "group", "having", "order", "limit", "distinct"},
    exp.From: {"this"},
    exp.Join: {"this", "on", "side", "kind"},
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
for _binary in (exp.EQ, exp.NEQ, exp.GT, exp.GTE, exp.LT, exp.LTE, exp.And, exp.Or, exp.Is,
                exp.Add, exp.Sub, exp.Mul):
    _NODE_ARGS[_binary] = {"this", "expression"}

_IDENTIFIER = re.compile(r"[a-z_][a-z_0-9]{0,62}")
_MAX_SQL_LENGTH = 16_384
_MAX_NODES = 512


def _nodes(tree: exp.Select) -> None:
    for index, node in enumerate(tree.walk()):
        allowed = _NODE_ARGS.get(type(node))
        active_args = {name for name, value in node.args.items() if value not in (None, False, [])}
        if allowed is None and isinstance(node, exp.Func):
            raise SQLValidationError(RejectionReason.DISALLOWED_FUNCTION)
        if index >= _MAX_NODES or allowed is None or not active_args <= allowed:
            raise SQLValidationError(RejectionReason.UNSUPPORTED_SYNTAX)
        if isinstance(node, exp.Identifier) and not _IDENTIFIER.fullmatch(node.name):
            raise SQLValidationError(RejectionReason.UNSUPPORTED_SYNTAX)
        if isinstance(node, exp.Star) and not isinstance(node.parent, exp.Count):
            raise SQLValidationError(RejectionReason.DISALLOWED_COLUMN)
        if isinstance(node, exp.Join):
            if node.side not in ("", "LEFT") or node.kind not in ("", "INNER", "OUTER") or not node.args.get("on"):
                raise SQLValidationError(RejectionReason.UNSUPPORTED_SYNTAX)
        if isinstance(node, exp.Limit):
            value = node.expression
            if not isinstance(value, exp.Literal) or not value.is_int or not re.fullmatch(r"[0-9]{1,5}", value.this) or int(value.this) > 10_000:
                raise SQLValidationError(RejectionReason.UNSUPPORTED_SYNTAX)


def _validate_relations_and_columns(tree: exp.Select) -> None:
    tables = load_schema_metadata()["tables"]
    sources: dict[str, set[str]] = {}
    for relation in tree.find_all(exp.Table):
        alias = relation.alias_or_name
        if relation.db != "public" or relation.name not in tables or alias in sources:
            raise SQLValidationError(RejectionReason.DISALLOWED_RELATION)
        sources[alias] = {column["name"] for column in tables[relation.name]["columns"]}
    if not sources:
        raise SQLValidationError(RejectionReason.DISALLOWED_RELATION)

    output_aliases = {projection.alias for projection in tree.expressions if isinstance(projection, exp.Alias)}
    for column in tree.find_all(exp.Column):
        if column.table:
            present = column.name in sources.get(column.table, set())
        else:
            matches = sum(column.name in names for names in sources.values())
            direct_order_alias = (
                isinstance(column.parent, exp.Ordered)
                and isinstance(column.parent.parent, exp.Order)
                and column.name in output_aliases
            )
            present = matches == 1 or direct_order_alias
        if not present:
            raise SQLValidationError(RejectionReason.DISALLOWED_COLUMN)


def validate_sql(sql: str, *, row_limit: int | None = None) -> ValidatedQuery:
    """Parse a single SELECT and return canonical text with bound string literals."""
    if not sql.strip() or len(sql) > _MAX_SQL_LENGTH or "\x00" in sql:
        raise SQLValidationError(RejectionReason.INVALID_SQL)

    try:
        tokens = tokenize(sql, read="postgres")
        if not tokens:
            raise SQLValidationError(RejectionReason.INVALID_SQL)
        if tokens[0].token_type is not TokenType.SELECT:
            raise SQLValidationError(RejectionReason.UNSUPPORTED_SYNTAX)
        statements = parse(sql, read="postgres", error_level=ErrorLevel.RAISE, error_message_context=0)
        if len(statements) != 1:
            raise SQLValidationError(RejectionReason.STATEMENT_COUNT)
        tree = statements[0]
        if type(tree) is not exp.Select:
            raise SQLValidationError(RejectionReason.UNSUPPORTED_SYNTAX)
        _nodes(tree)
        _validate_relations_and_columns(tree)
        relations = tuple(sorted({table.name for table in tree.find_all(exp.Table)}))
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
