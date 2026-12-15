"""Offline benchmark invariants."""

from scripts.benchmark import cases, main, summarize
import json


def test_paired_benchmark(capsys, monkeypatch):
    def forbidden(*args, **kwargs):
        raise AssertionError("Unexpected external access")

    monkeypatch.setattr("psycopg.connect", forbidden)
    monkeypatch.setattr("socket.socket.connect", forbidden)
    assert len({question for question, _, _ in cases()}) == 100
    main()
    report = json.loads(capsys.readouterr().out)
    assert report["baseline"]["outcomes"] == {"accepted": 100}
    assert report["assisted"]["outcomes"] == {"accepted": 100}
    assert report["clarification"]["resolution"] == [50, 50, 1.0]
    assert report["clarification"]["intent_match"] == [100, 100, 1.0]
    assert report["clarification"]["unnecessary"] == [0, 50, 0.0]
    assert report["misses"] == []
    assert report["baseline"]["execution_accuracy"] is None
    assert report["assisted"]["execution_accuracy"] is None


def test_score_denominators():
    assert summarize([])["precision"] == [0, 0, None]
    rows = [
        dict(ambiguous=True, asked=True, match=False),
        dict(ambiguous=True, asked=False, match=False),
        dict(ambiguous=False, asked=True, match=True),
    ]
    scores = summarize(rows)
    assert scores["precision"] == scores["recall"] == [1, 2, 0.5]
    assert scores["f1"] == [2, 4, 0.5]
    assert scores["resolution"] == [0, 2, 0.0]
    assert scores["unnecessary"] == [1, 1, 1.0]
