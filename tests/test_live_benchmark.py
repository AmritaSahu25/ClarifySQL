"""Verify live-run accounting without contacting either service."""
from unittest.mock import Mock

from app.llm.exceptions import ProviderError, ProviderFailure
from app.services.sql_executor import QueryResult
from scripts.benchmark import OfflineProbe, SQLGenerator
from scripts.benchmark_live import run


def test_constant_count_exercises_every_assignment():
    generator = SQLGenerator(OfflineProbe(), provider_name="fixture", model="test")
    evaluate = Mock(return_value=QueryResult(("count",), ((5000,),), False))
    report = run(generator, evaluate, interval=0)
    assert evaluate.call_count == report["calls"] == 200
    assert report["stopped"] is None
    for mode in ("baseline", "assisted"):
        assert report[mode]["counts"] == {"correct": 1, "incorrect": 99}
        assert report[mode]["candidates"] == 100


def test_quota_stops_without_retry_and_preserves_denominators():
    generator, evaluate = Mock(), Mock()
    generator.generate.side_effect = ProviderError(ProviderFailure.QUOTA)
    report = run(generator, evaluate, interval=0)
    assert report["calls"] == 1
    assert report["stopped"] == "quota"
    assert report["baseline"]["counts"] == {"provider_error": 1, "missing": 99}
    assert report["assisted"]["counts"] == {"missing": 100}
    evaluate.assert_not_called()
