"""Offline scoring regression. No SQL or remote provider."""
from decimal import Decimal

import pytest

from scripts.execution_scoring import Answer, Failure, QueryResult, answer_key, compare, outcome, ranked_rows


def test_snapshot_answers():
    key = answer_key()
    assert len(key) == 100
    assert sum(len(a.rows) > 100 for a in key.values()) == 35
    assert sum(not a.rows for a in key.values()) == 10
    assert all("Home Audio" in q for q, a in key.items() if not a.rows)
    assert key["Total revenue"].rows == ((Decimal("56713581.34"),),)
    assert key["Count orders placed"].rows == ((5000,),)
    assert key["Completed orders"].rows == ((4250,),)
    assert key["Total revenue last month"].rows[0][0] == key["Revenue by month"].rows[-1][1]
    assert key["Top 5 products by units sold"].rows[0] == (3, "USB Cable 100", 1906)
    assert key["Top 3 product ranks by revenue"].rows[0][1] == "Notebook PC 107"
    assert key["Best selling products by distinct orders"].rows[0][1] == "Earbuds 100"


def test_dense_ties_and_stable_ids():
    products = {i: (1, str(i)) for i in range(1, 5)}
    values = {2: 9, 1: 9, 3: 8, 4: 7}
    assert [r[0] for r in ranked_rows(values, products, 2, True).rows] == [1, 2, 3]
    assert [r[0] for r in ranked_rows(values, products, 1, False).rows] == [1]


def test_order_duplicates_empty_and_types():
    answer = Answer(1, ((1,), (1,), (2,)))
    for rows in [((1,), (2,)), ((2,), (1,), (1,)), ((True,), (1,), (2,))]:
        assert outcome(answer, QueryResult(("x",), rows, False)) == "incorrect"
    assert outcome(Answer(1, ()), QueryResult(("x",), (), False)) == "correct"
    assert outcome(Answer(2, ()), QueryResult(("x",), (), False)) == "incorrect"
    assert outcome(Answer(1, ((None,),)), QueryResult(("x",), ((0,),), False)) == "incorrect"


@pytest.mark.parametrize("failure", list(Failure))
def test_all_assignments_count(failure):
    answer = Answer(1, ((1,),))
    hit = QueryResult(("alias",), answer.rows, False)
    key = {"a": answer, "b": answer, "c": Answer(1, ((1,),) * 101)}
    cut = QueryResult(("x",), ((1,),) * 100, True)
    report = compare(key, {"a": hit, "b": failure, "c": cut}, {"b": hit})
    assert report["baseline"]["accuracy"] == report["assisted"]["accuracy"] == 1 / 3
    assert report["baseline"]["within_limit_accuracy"] == 0.5
    assert report["baseline"]["counts"] == {"correct": 1, failure.value: 1, "truncated": 1}
    assert report["assisted"]["counts"]["missing"] == 2
    assert report["gained"] == report["lost"] == 1
    assert compare({"c": key["c"]}, {}, {})["baseline"]["within_limit_accuracy"] is None
    with pytest.raises(ValueError):
        compare(key, {"extra": hit}, {})


@pytest.mark.parametrize(("columns", "rows", "reason"), [
    (("x",), ((1,), (2,)), "column_count"),
    (("x", "y"), ((1, "a"),), "row_count"),
    (("x", "y"), ((2, "b"), (1, "a")), "ordering"),
    (("x", "y"), ((1, "a"), (2, "private_value")), "value"),
])
def test_mismatch_summary_preserves_strict_scores(columns, rows, reason):
    key = {"question": Answer(2, ((1, "a"), (2, "b")))}
    result = compare(key, {"question": QueryResult(columns, rows, False)}, {})
    assert result["baseline"]["counts"] == {"incorrect": 1}
    assert result["baseline"]["mismatches"] == {reason: 1}
    assert "private_value" not in str(result)
