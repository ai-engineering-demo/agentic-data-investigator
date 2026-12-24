"""Data page: what the published snapshot contains, so a reader can judge the agents' answers."""

import altair as alt
import pandas as pd
import streamlit as st

from replay.catalog import load_cases, load_catalog, load_evaluation, load_sales

# Categorical slots 1 and 2 of the validated default palette (dataviz skill), one per month.
MONTH_COLORS = {"2026-10": "#257de0", "2026-11": "#f47230"}
MEASURES = {"gross_revenue": "Gross", "discount_amount": "Discounts", "refund_amount": "Refunds",
            "net_revenue": "Net"}


def month_color() -> alt.Color:
    return alt.Color("month:N", title=None, legend=alt.Legend(orient="top"),
                     scale=alt.Scale(domain=list(MONTH_COLORS), range=list(MONTH_COLORS.values())))


def grouped_bars(frame: pd.DataFrame, x: str, y: str, y_title: str, fmt: str) -> alt.Chart:
    """One bar per month inside each x group, with a hover tooltip."""
    return alt.Chart(frame).mark_bar(cornerRadiusEnd=4).encode(
        x=alt.X(f"{x}:N", title=None, sort=None, axis=alt.Axis(labelAngle=0)),
        xOffset=alt.XOffset("month:N"),
        y=alt.Y(f"{y}:Q", title=y_title),
        color=month_color(),
        tooltip=[alt.Tooltip(f"{x}:N"), alt.Tooltip("month:N"), alt.Tooltip(f"{y}:Q", format=fmt)],
    ).properties(height=280)


def monthly_components(sales: pd.DataFrame) -> pd.DataFrame:
    totals = sales.groupby("month")[list(MEASURES)].sum().round(2).reset_index()
    long = totals.melt(id_vars="month", var_name="measure", value_name="eur")
    long["measure"] = long["measure"].map(MEASURES)
    return long


def daily_net(sales: pd.DataFrame) -> alt.Chart:
    daily = sales.groupby(["sale_date", "month"])["net_revenue"].sum().round(2).reset_index()
    return alt.Chart(daily).mark_bar(cornerRadiusEnd=2).encode(
        x=alt.X("sale_date:T", title=None),
        y=alt.Y("net_revenue:Q", title="Net revenue (EUR)"),
        color=month_color(),
        tooltip=[alt.Tooltip("sale_date:T", title="date"), alt.Tooltip("net_revenue:Q", format=",.2f")],
    ).properties(height=220)


def overview(sales: pd.DataFrame) -> None:
    a, b, c, d = st.columns(4)
    a.metric("Order lines (sales rows)", len(sales))
    b.metric("Products", sales["product_id"].nunique())
    c.metric("Categories", sales["category"].nunique())
    first, last = sales["sale_date"].min(), sales["sale_date"].max()
    d.metric(f"Sale dates, {first:%Y}", f"{first:%b} {first.day} → {last:%b} {last.day}")
    net = sales.groupby("month")["net_revenue"].sum().round(2)
    a, b, _, _ = st.columns(4)
    a.metric("Net revenue 2026-10", f"€{net['2026-10']:,.2f}")
    change = net["2026-11"] - net["2026-10"]
    # The sign must lead the delta string, or Streamlit shows a decrease as a green up arrow.
    b.metric("Net revenue 2026-11", f"€{net['2026-11']:,.2f}", f"{'-' if change < 0 else '+'}€{abs(change):,.2f}")


def charts(sales: pd.DataFrame) -> None:
    st.subheader("Net = gross − discounts − refunds, by month")
    st.altair_chart(grouped_bars(monthly_components(sales), "measure", "eur", "EUR", ",.2f"), width="stretch")
    left, right = st.columns(2)
    by_category = sales.groupby(["category", "month"])[["net_revenue", "quantity"]].sum().round(2).reset_index()
    with left:
        st.subheader("Net revenue by category")
        st.altair_chart(grouped_bars(by_category, "category", "net_revenue", "EUR", ",.2f"), width="stretch")
    with right:
        st.subheader("Units sold by category")
        st.altair_chart(grouped_bars(by_category, "category", "quantity", "Units", ",d"), width="stretch")
    st.subheader("Net revenue per sale date")
    st.altair_chart(daily_net(sales), width="stretch")
    st.caption("A day without bars has no order lines. That alone does not show missing data.")
    with st.expander("Table view: month × category"):
        table = sales.groupby(["month", "category"])[[*MEASURES, "quantity"]].sum().round(2).reset_index()
        st.dataframe(table.rename(columns=MEASURES | {"quantity": "Units"}), hide_index=True)


def pipeline(reconciliation: dict) -> None:
    r = reconciliation
    st.subheader("How the published snapshot was cleaned")
    st.markdown(f"The batch job published `{r['data_version']}` (transformation revision "
                f"`{r['transformation_revision']}`) and excluded the second copy of `{r['excluded_sale_id']}` "
                f"(source line {r['excluded_source_line']}).")
    a, b, c = st.columns(3)
    a.metric("Raw October rows", r["raw_october_rows"])
    b.metric("Published October rows", r["clean_october_rows"])
    c.metric("Excluded rows", r["raw_october_rows"] - r["clean_october_rows"])
    st.markdown(f"October net revenue: raw €{r['raw_october_net_revenue']:,.2f} − published "
                f"€{r['clean_october_net_revenue']:,.2f} = **€{r['excluded_net_revenue']:,.2f}** removed.")


def questions() -> None:
    st.subheader("Questions used in the evaluation")
    rows = [{"case": case_id, "question": case["question"], "pass rule": case["pass_rule"],
             "scored by": "Code + author" if case["human_checks"] else "Code",
             "threshold": f"{case['threshold']['passes']}/{case['threshold']['of']}"}
            for case_id, case in load_cases().items()]
    st.table(pd.DataFrame(rows), hide_index=True)
    st.caption("Code scores every case with fixed rules. Where the author is named, the author also judges the "
               "explanation, from an AI-drafted review.")
    st.caption("Open the Investigation replay page to see how the agents answered each one.")


def data_page() -> None:
    catalog = load_catalog()
    sales = load_sales(catalog["data"]["version"])
    st.title("The data the agents query")
    st.markdown("Two tables published by the data platform's batch job and served read-only over MCP: "
                "`sales` (one row per order line, money in EUR) and `products` (identifier, name, category). "
                "Gross revenue = quantity × unit price; net revenue = gross − discounts − refunds.")
    overview(sales)
    charts(sales)
    pipeline(load_evaluation(catalog["data"]["reconciliation_from"])["reconciliation"])
    questions()
