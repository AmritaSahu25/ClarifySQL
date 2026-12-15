"""Evaluate both generation paths on the revised synthetic benchmark."""
import argparse
from collections import Counter
import json
from math import ceil
from statistics import median
from time import monotonic, sleep

from scripts.benchmark import cases, apply_reply, start_clarification, ClarificationReply, PendingClarification
from scripts.execution_scoring import answer_key, compare, Failure, diagnose
from app.llm.exceptions import ProviderError
from app.schemas.intent import ClearIntent
from app.services.sql_executor import SQLExecutionError
from app.services.sql_validation import SQLValidationError


def run(generator, evaluate, *, interval=13):
    key = answer_key(revised=True)
    results = [{}, {}]
    times = [[], []]
    candidates = [0, 0]
    errors = [Counter(), Counter()]
    last = 0
    calls = 0
    stopped = None
    for index, (question, _, reply) in enumerate(cases(revised=True)):
        for mode in ((0, 1) if index % 2 == 0 else (1, 0)):
            sleep(max(0, interval - (monotonic() - last)))
            start = monotonic()
            try:
                if mode:
                    state = start_clarification(question)
                    if isinstance(state, PendingClarification) and reply:
                        state = apply_reply(state, ClarificationReply(question_id=state.question.id, answer=reply))
                    if not isinstance(state, ClearIntent):
                        results[mode][question] = Failure.UNRESOLVED
                        continue
                assert calls < 200
                calls += 1
                last = monotonic()
                candidate = generator.generate_assisted(state) if mode else generator.generate(question)
                candidates[mode] += int(candidate.response.status == "candidate")
                table = evaluate(candidate)
                results[mode][question] = Failure.UNSUPPORTED if table is None else table
            except ProviderError as exc:
                errors[mode][exc.reason.value] += 1
                results[mode][question] = Failure.PROVIDER
                if exc.reason.value in {"quota", "rate_limit", "authentication", "model_unavailable"}:
                    stopped = exc.reason.value
            except SQLValidationError as exc:
                errors[mode][exc.reason.value] += 1
                results[mode][question] = Failure.REJECTED
                if exc.reason.value == "policy_unavailable":
                    stopped = exc.reason.value
            except SQLExecutionError as exc:
                errors[mode][exc.reason.value] += 1
                results[mode][question] = Failure.EXECUTION
                if exc.reason.value == "unsafe_connection":
                    stopped = exc.reason.value
            finally:
                times[mode].append(monotonic() - start)
            print(index + 1, ("baseline", "assisted")[mode], diagnose(key[question], results[mode][question]), flush=True)
            if stopped:
                break
        if stopped:
            break
    report = compare(key, *results, revised=True)
    for i, mode in enumerate(("baseline", "assisted")):
        values = sorted(times[i])
        report[mode].update(candidates=candidates[i], errors=dict(errors[i]),
                            median_seconds=median(values) if values else None,
                            p95_seconds=values[ceil(.95 * len(values))-1] if values else None)
    return dict(calls=calls, stopped=stopped, **report)


def main():
    import os
    from functools import partial
    import psycopg
    from app.core.config import get_llm_settings
    from app.llm.factory import create_provider
    from app.services.sql_executor import evaluate_candidate
    from app.services.sql_generator import SQLGenerator
    from scripts.seed_db import check_target, verify, SNAPSHOT

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--allow-live-gemini", required=True, action="store_true")
    parser.add_argument("--allow-execution", required=True, action="store_true")
    parser.parse_args()
    port = int(os.environ["CLARIFYSQL_TEST_PORT"])
    password = os.environ["CLARIFYSQL_TEST_APP_PASSWORD"]
    with psycopg.connect(host="127.0.0.1", hostaddr="127.0.0.1", port=port, dbname="clarifysql_test",
                         user="clarifysql_app", password=password, connect_timeout=5) as conn:
        conn.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
        check_target(conn, "clarifysql_test", reading=True)
        verify(conn)
    settings = get_llm_settings().model_copy(update={"llm_max_retries": 0})
    generator = SQLGenerator(create_provider(settings), provider_name="gemini", model=settings.gemini_model)
    report = run(generator, partial(evaluate_candidate, port=port, password=password, benchmark=True))
    print(json.dumps(dict(model=settings.gemini_model, snapshot=SNAPSHOT, **report)), flush=True)


if __name__ == "__main__":
    main()
