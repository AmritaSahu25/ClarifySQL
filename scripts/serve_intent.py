"""Local opt-in API for Gemini interpretation only. Requires separate live approval."""
import argparse

import uvicorn

from app.main import app


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--allow-live-gemini", action="store_true", required=True,
        help="Send unsupported synthetic questions to Gemini for interpretation.",
    )
    parser.parse_args(argv)
    from app.llm.factory import create_intent_provider

    # Keep the normal app offline after the local server returns, even on failure.
    previous = app.state.intent_factory
    try:
        app.state.intent_factory = create_intent_provider
        uvicorn.run(app, host="127.0.0.1", port=8000, workers=1, access_log=False)
    finally:
        app.state.intent_factory = previous


if __name__ == "__main__":
    main()
