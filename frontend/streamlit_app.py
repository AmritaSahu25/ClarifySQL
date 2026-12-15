"""ClarifySQL's local Streamlit interface."""

import os
from uuid import uuid4

import pandas as pd
import streamlit as st

from app.schemas.clarification import UnresolvedClarification
from app.schemas.intent import AnalyticalIntent, UnsupportedIntent
from app.schemas.query_api import CandidateResponse, ExecutedResponse, IntentReadyResponse, PendingResponse, RejectedResponse
from frontend.api import APIError, QueryAPI


def show_intent(intent: AnalyticalIntent, heading: str = "Resolved intent") -> None:
    st.subheader(heading)
    if intent.metric is not None:
        st.text(f"Metric: {intent.metric.value.replace('_', ' ').capitalize()}")
    if intent.dimension:
        st.text(f"Group by: {intent.dimension.capitalize()}")
    if intent.filters.category:
        st.text(f"Category: {intent.filters.category}")
    if intent.period:
        st.text(f"Period: {intent.period.start} to {intent.period.end} (exclusive), {intent.period.timezone}")
    if intent.ranking is not None:
        unit = "customers" if intent.dimension == "customer" else "ranks"
        limit = f"All {unit}" if intent.ranking.limit is None else f"Top {intent.ranking.limit} {unit}"
        ties = " · ties included" if intent.ranking.include_cutoff_ties else ""
        st.text(f"Ranking: {limit}{ties}")


def reset(api: QueryAPI, pending: PendingResponse | None) -> None:
    if pending:
        try:
            api.reset(str(pending.session_id))
        except APIError as exc:
            if exc.status != 404:
                st.session_state.error = str(exc)
                return
    for key in ("result", "error", "restart_required", "question", "submitted_question"):
        st.session_state.pop(key, None)


def collect_question(api: QueryAPI) -> None:
    with st.form("ask"):
        question = st.text_area("Question", placeholder="Revenue by month", max_chars=2000, key="question")
        submitted = st.form_submit_button("Submit question", type="primary")
    if submitted:
        st.session_state.pop("result", None)
        st.session_state.pop("error", None)
        if not question.strip():
            st.session_state.error = "Enter a question."
            st.rerun()
        try:
            st.session_state.result = api.start(question.strip())
            st.session_state.submitted_question = question.strip()
        except APIError as exc:
            st.session_state.error = str(exc)
        st.rerun()


def collect_reply(api: QueryAPI, pending: PendingResponse) -> None:
    clarification = pending.clarification
    prompt = clarification.question
    field = clarification.assessment.ambiguity.field
    st.subheader("Review AI interpretation" if field == "confirmation" else "Clarification")
    st.text(prompt.text)
    if clarification.feedback:
        st.warning("Choose one of the options below.")
    show_intent(clarification.assessment.intent, "Scope so far")
    if st.session_state.get("restart_required"):
        return
    ranking = clarification.assessment.intent.dimension in ("product", "customer")
    titles = {
        "metric": "Ranking metric" if ranking else "Sales metric",
        "confirmation": "Confirm interpretation",
        "period": "Reporting period", "grouping": "Group by", "limit": "Number of customers",
    }
    choices = {option.label: option.value for option in prompt.options}
    with st.form(f"reply-{prompt.id}"):
        answer = st.radio(titles[field], options=list(choices), index=None, key=str(prompt.id))
        submitted = st.form_submit_button(
            "Submit clarification", type="primary",
        )
    if submitted and answer is None:
        st.session_state.error = "Choose an option before continuing."
    if submitted and answer is not None:
        st.session_state.pop("error", None)
        try:
            st.session_state.result = api.reply(str(pending.session_id), str(prompt.id), choices[answer])
        except APIError as exc:
            st.session_state.error = str(exc)
            if exc.status in (404, 422, 502, 503, 504):
                st.session_state.pop("result", None)
            elif exc.status == 409:
                st.session_state.restart_required = True
        st.rerun()


def show_result(result: ExecutedResponse) -> None:
    st.subheader("Query results")
    if not result.rows:
        st.info("No rows matched this question.")
        return
    # PostgreSQL permits repeated labels. Arrow requires unique column names.
    labels = []
    for column in result.columns:
        label = column
        suffix = 2
        while label in labels:
            label = f"{column} ({suffix})"
            suffix += 1
        labels.append(label)
    frame = pd.DataFrame(result.rows, columns=labels)
    if result.truncated:
        unit = "row" if len(frame) == 1 else "rows"
        st.warning(f"Showing the first {len(frame)} {unit}. The query returned more.")
    if frame.shape == (1, 1):
        value = result.rows[0][0]
        st.metric(labels[0], "No value" if value is None else str(value))
        return
    st.dataframe(frame, hide_index=True)

    dimension = result.intent.dimension
    if dimension == "month" and len(labels) == 2:
        dates = pd.to_datetime(frame.iloc[:, 0], format="%Y-%m-%d", errors="coerce")
        values = pd.to_numeric(frame.iloc[:, 1], errors="coerce")
        if dates.notna().all() and values.notna().all():
            st.line_chart(pd.DataFrame({"Month": dates, "Value": values}), x="Month", y="Value")
    elif dimension == "product" and len(labels) == 3 and result.intent.ranking:
        top = frame.head(10)
        values = pd.to_numeric(top.iloc[:, 2], errors="coerce")
        if values.notna().all():
            products = top.iloc[:, 1].astype(str) + " (" + top.iloc[:, 0].astype(str) + ")"
            st.caption(f"First {len(top)} products in query order")
            st.bar_chart(pd.DataFrame({"Product": products, "Value": values}),
                         x="Product", y="Value", sort=False, horizontal=True)


def show_demo_tables(api: QueryAPI) -> None:
    st.divider()
    st.subheader("Sample results")
    st.caption("Synthetic examples independent of your question. No SQL was run.")
    sample = st.radio("Sample rows", ["populated", "empty"], format_func=str.capitalize, horizontal=True)
    try:
        table = api.sample(sample)
    except APIError as exc:
        st.error(str(exc))
        return
    if not table.product_units:
        st.info("No rows returned by this fixture.")
    st.dataframe(
        pd.DataFrame(table.product_units, columns=["Product", "Units sold"]),
        hide_index=True,
    )


def main() -> None:
    st.set_page_config(page_title="ClarifySQL")
    demo = os.getenv("CLARIFYSQL_DEMO") == "1"
    if "visitor" not in st.session_state:
        st.session_state.visitor = uuid4().hex
    api = QueryAPI(demo=demo, visitor=st.session_state.visitor)
    st.title("ClarifySQL")
    if demo:
        st.caption("Offline demo with synthetic fixtures.")
    else:
        st.caption("Use synthetic questions only. The AI result server sends questions or resolved requests to Gemini. "
                   "The server can execute validated reports on synthetic data.")
    if demo:
        st.markdown(
            'Try "Top products last month" to choose a metric, "Orders placed" '
            'to inspect a fixed SQL example, or "Revenue by month" to see a rejection. '
            'Use synthetic questions only. No live AI or database queries.'
        )
    result = st.session_state.get("result")
    pending = result if isinstance(result, PendingResponse) else None
    if result is not None or st.session_state.get("question"):
        st.button("Reset session", on_click=reset, args=(api, pending))
    if not demo and result is None:
        st.caption('Try "Top customers" or "Sales trends" to answer one question at a time.')
    if pending:
        st.text(st.session_state.submitted_question)
        collect_reply(api, pending)
    else:
        collect_question(api)

    if st.session_state.get("error"):
        st.error(st.session_state.error)

    if isinstance(result, (ExecutedResponse, IntentReadyResponse, CandidateResponse, RejectedResponse)):
        show_intent(result.intent)
    if isinstance(result, ExecutedResponse):
        show_result(result)
    elif isinstance(result, IntentReadyResponse):
        st.caption("Intent ready for review. No SQL was executed.")
    elif isinstance(result, CandidateResponse):
        response = result.result.response
        if result.status == "candidate" and response.sql:
            st.subheader("SQL candidate")
            st.caption("Not executed")
            st.code(response.sql, language="sql")
        else:
            st.warning("The provider could not produce a SQL candidate.")
        st.text(response.interpretation)
        for assumption in response.assumptions:
            st.text(f"Assumption: {assumption}")
    elif isinstance(result, RejectedResponse):
        st.warning(f"SQL candidate rejected by policy ({result.reason.value.replace('_', ' ')}).")
    elif isinstance(result, UnsupportedIntent):
        if result.reason == "unavailable_data":
            st.warning("The requested metric is unavailable in the dataset.")
        else:
            st.warning("This question falls outside the supported analytics.")
    elif isinstance(result, UnresolvedClarification):
        if result.reason == "declined":
            st.info("Interpretation discarded. Rephrase your question and try again.")
        else:
            st.warning("The clarification limit was reached. Start a new question.")
            show_intent(result.intent, "Partial intent")

    if demo:
        show_demo_tables(api)


if __name__ == "__main__":
    main()
