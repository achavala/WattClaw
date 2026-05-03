"""Streamlit dashboard for WattClaw.

Run via:  wattclaw dashboard --repo <path>
which calls:  streamlit run -m wattclaw.dashboard -- --repo <path>

Pages:
  1. AI Coding Power Bill — pick two events to compare
  2. Program totals
  3. Evidence packets
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

try:
    import streamlit as st
except ImportError as e:  # pragma: no cover
    raise SystemExit(
        "streamlit is not installed. `pip install streamlit` and re-run."
    ) from e

from .index.sqlite_store import IndexStore
from .telemetry.evidence_packet import build_packet
from .telemetry.renderer import render_markdown
from .telemetry.savings_report import compare_event_pair, program_report


def _parse_repo() -> str:
    parser = argparse.ArgumentParser(add_help=False)
    parser.add_argument("--repo", default=".")
    args, _ = parser.parse_known_args()
    return str(Path(args.repo).resolve())


def main() -> None:
    repo = _parse_repo()
    st.set_page_config(page_title="WattClaw", layout="wide")
    st.title("WattClaw — AI Coding Power Bill")
    st.caption(f"Repo: `{repo}`")

    with IndexStore(repo) as store:
        repo_id = store.get_repo_id()
        if repo_id is None:
            st.error("No index found. Run `wattclaw scan` in this repo first.")
            return

        page = st.sidebar.radio("Page", ["Power Bill (A/B)", "Program totals", "Evidence packets"])

        events = store.events_for_repo(repo_id)
        baseline_ids = [e["event_id"] for e in events if e["arm"] == "baseline"]
        wattclaw_ids = [e["event_id"] for e in events if e["arm"] == "wattclaw"]

        if page == "Power Bill (A/B)":
            if not baseline_ids or not wattclaw_ids:
                st.info("Run `wattclaw bench '<task>'` to populate baseline/wattclaw arms.")
                return
            col1, col2 = st.columns(2)
            base_eid = col1.selectbox("Baseline event", baseline_ids)
            wc_eid = col2.selectbox("WattClaw event", wattclaw_ids)
            cmp = compare_event_pair(store, base_eid, wc_eid)
            st.subheader("KPIs")
            st.dataframe(cmp["rows"], use_container_width=True)
            band = cmp["energy_band_pct"]
            st.metric(
                "Estimated remote-energy reduction band",
                f"{band['low']:.1f}% – {band['high']:.1f}%",
            )

        elif page == "Program totals":
            rep = program_report(store, repo_id)
            cols = st.columns(4)
            cols[0].metric("Events", rep.events)
            cols[1].metric("AI spend", f"${rep.total_cost_usd:.2f}")
            cols[2].metric("Frontier avoidance", f"{rep.frontier_avoidance_rate*100:.1f}%")
            cols[3].metric("Local resolution", f"{rep.local_resolution_rate*100:.1f}%")
            cols2 = st.columns(2)
            cols2[0].metric("Failed-attempt spend", f"${rep.total_failed_cost_usd:.2f}")
            cols2[1].metric("Avg cloud exposure", f"{rep.avg_cloud_exposure_pct:.2f}%")
            st.metric("Estimated remote energy (kWh, mid)", f"{rep.energy_kwh_mid_total:.4f}")

        elif page == "Evidence packets":
            all_ids = [e["event_id"] for e in events]
            if not all_ids:
                st.info("No events recorded yet.")
                return
            eid = st.selectbox("Event", all_ids)
            pkt = build_packet(store, eid)
            st.code(pkt["packet_hash"])
            st.markdown(render_markdown(pkt))
            st.download_button(
                "Download canonical JSON",
                data=pkt["canonical_json"],
                file_name=f"{eid}.json",
                mime="application/json",
            )


if __name__ == "__main__":
    main()
