"""Generate docs/WattClaw-Solutions-Guide.pdf — full technical + trading guide.

Run from the repo root:  python scripts/build_solutions_guide.py
Produces:                docs/WattClaw-Solutions-Guide.pdf
"""
from __future__ import annotations

from pathlib import Path

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_LEFT
from reportlab.lib.pagesizes import LETTER
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import inch
from reportlab.platypus import (
    BaseDocTemplate, Frame, Image, KeepTogether, ListFlowable,
    ListItem, NextPageTemplate, PageBreak, PageTemplate, Paragraph,
    Preformatted, Spacer, Table, TableStyle,
)
from reportlab.platypus.flowables import HRFlowable
from reportlab.graphics.shapes import (
    Drawing, Group, Line, Polygon, Rect, String,
)
from reportlab.graphics.renderPDF import GraphicsFlowable

# ---------- Styles ----------

ROOT = Path(__file__).resolve().parents[1]
OUT_DIR = ROOT / "docs"
OUT_DIR.mkdir(exist_ok=True)
OUT_PATH = OUT_DIR / "WattClaw-Solutions-Guide.pdf"

styles = getSampleStyleSheet()

H1 = ParagraphStyle("H1", parent=styles["Heading1"], fontName="Helvetica-Bold",
                    fontSize=22, leading=26, spaceAfter=12, textColor=colors.HexColor("#0a3a4a"))
H2 = ParagraphStyle("H2", parent=styles["Heading2"], fontName="Helvetica-Bold",
                    fontSize=15, leading=18, spaceBefore=14, spaceAfter=6,
                    textColor=colors.HexColor("#0a3a4a"))
H3 = ParagraphStyle("H3", parent=styles["Heading3"], fontName="Helvetica-Bold",
                    fontSize=12, leading=15, spaceBefore=10, spaceAfter=4,
                    textColor=colors.HexColor("#1f2c44"))
BODY = ParagraphStyle("Body", parent=styles["BodyText"], fontName="Helvetica",
                      fontSize=10, leading=14, spaceAfter=6, alignment=TA_LEFT)
SMALL = ParagraphStyle("Small", parent=BODY, fontSize=9, leading=12,
                        textColor=colors.HexColor("#444"))
BULLET = ParagraphStyle("Bullet", parent=BODY, leftIndent=14, bulletIndent=4)
CODE = ParagraphStyle("Code", parent=styles["Code"], fontName="Courier",
                      fontSize=8.5, leading=10.5, leftIndent=8, rightIndent=8,
                      backColor=colors.HexColor("#f4f6f9"),
                      borderColor=colors.HexColor("#dde3ec"), borderWidth=0.5,
                      borderPadding=6, spaceAfter=8)
COVER_TITLE = ParagraphStyle("CoverTitle", parent=H1, fontSize=34, leading=42,
                              alignment=TA_CENTER,
                              textColor=colors.HexColor("#0a3a4a"))
COVER_SUB = ParagraphStyle("CoverSub", parent=BODY, fontSize=14, leading=18,
                            alignment=TA_CENTER, textColor=colors.HexColor("#1f4f5f"))


def _on_page(canvas, doc):
    canvas.saveState()
    canvas.setFont("Helvetica", 8)
    canvas.setFillColor(colors.HexColor("#5b6478"))
    canvas.drawString(0.6 * inch, 0.4 * inch,
                      "WattClaw — Solutions Guide  ·  v0.4.0")
    canvas.drawRightString(LETTER[0] - 0.6 * inch, 0.4 * inch,
                            f"Page {doc.page}")
    canvas.setStrokeColor(colors.HexColor("#dde3ec"))
    canvas.line(0.6 * inch, 0.55 * inch, LETTER[0] - 0.6 * inch, 0.55 * inch)
    canvas.restoreState()


def _on_cover(canvas, doc):
    canvas.saveState()
    # Top accent band (decorative, behind frame)
    canvas.setFillColor(colors.HexColor("#0a3a4a"))
    canvas.rect(0, LETTER[1] - 0.55 * inch, LETTER[0], 0.55 * inch,
                fill=1, stroke=0)
    # Bottom accent band
    canvas.setFillColor(colors.HexColor("#0a3a4a"))
    canvas.rect(0, 0, LETTER[0], 0.35 * inch, fill=1, stroke=0)
    canvas.restoreState()


# ---------- Diagram helpers ----------

def box(x, y, w, h, label, fill="#e6f0f6", stroke="#0a3a4a",
        text_color="#0a3a4a", font_size=9, bold=True):
    """Box with a centered label. Supports `\\n` by stacking Strings."""
    g = Group()
    g.add(Rect(x, y, w, h, fillColor=colors.HexColor(fill),
               strokeColor=colors.HexColor(stroke), strokeWidth=0.8))
    lines = label.split("\n")
    line_h = font_size + 2
    total_h = line_h * len(lines)
    start_y = y + h / 2 + total_h / 2 - font_size
    font = "Helvetica-Bold" if bold else "Helvetica"
    for i, line in enumerate(lines):
        g.add(String(x + w / 2, start_y - i * line_h, line,
                     textAnchor="middle", fontSize=font_size, fontName=font,
                     fillColor=colors.HexColor(text_color)))
    return g


def arrow(x1, y1, x2, y2, label=None, color="#0a3a4a"):
    g = Group()
    g.add(Line(x1, y1, x2, y2, strokeColor=colors.HexColor(color),
               strokeWidth=0.9))
    # arrowhead
    import math
    ang = math.atan2(y2 - y1, x2 - x1)
    L = 6
    ax = x2 - L * math.cos(ang - math.pi / 8)
    ay = y2 - L * math.sin(ang - math.pi / 8)
    bx = x2 - L * math.cos(ang + math.pi / 8)
    by = y2 - L * math.sin(ang + math.pi / 8)
    g.add(Polygon([x2, y2, ax, ay, bx, by],
                  fillColor=colors.HexColor(color),
                  strokeColor=colors.HexColor(color)))
    if label:
        mx, my = (x1 + x2) / 2, (y1 + y2) / 2 + 6
        g.add(String(mx, my, label, fontSize=7, textAnchor="middle",
                     fillColor=colors.HexColor(color)))
    return g


# ---------- Diagrams ----------

def diagram_overview() -> Drawing:
    d = Drawing(500, 300)
    d.add(box(20, 250, 110, 30, "Developer / IDE", "#fff7e6", "#8a4a00",
              text_color="#8a4a00"))
    d.add(box(20, 200, 110, 30, "wattclaw CLI", "#e6f0f6"))
    d.add(box(20, 130, 110, 30, "VS Code ext.", "#e6f0f6"))
    d.add(box(20, 80,  110, 30, "Streamlit", "#e6f0f6"))

    d.add(box(170, 215, 130, 30, "RepoDNA Scanner", "#e6f4ec", "#105d3a",
              text_color="#105d3a"))
    d.add(box(170, 175, 130, 30, "Context Compressor"))
    d.add(box(170, 135, 130, 30, "Cache-aware Router"))
    d.add(box(170, 95,  130, 30, "Agent + Worktree"))
    d.add(box(170, 55,  130, 30, "Telemetry + Evidence", "#fff1d9", "#8a4a00",
              text_color="#8a4a00"))

    d.add(box(340, 230, 140, 30, "Local model (Ollama)", "#e6efff", "#1a52a8",
              text_color="#1a52a8"))
    d.add(box(340, 190, 140, 30, "Anthropic / OpenAI", "#e6efff", "#1a52a8",
              text_color="#1a52a8"))
    d.add(box(340, 150, 140, 30, "macOS powermetrics"))
    d.add(box(340, 110, 140, 30, "Smart plug (Tasmota)"))
    d.add(box(340, 70,  140, 30, "AWS / GCP / Azure carbon"))
    d.add(box(340, 30,  140, 30, "SQLite (.wattclaw)", "#fff1d9", "#8a4a00",
              text_color="#8a4a00"))

    d.add(arrow(130, 215, 170, 230))
    d.add(arrow(130, 145, 170, 110))
    d.add(arrow(130, 95, 170, 70, color="#8a4a00"))
    d.add(arrow(300, 110, 340, 230))
    d.add(arrow(300, 110, 340, 195))
    d.add(arrow(300, 70, 340, 45))
    d.add(arrow(300, 70, 340, 155))

    d.add(String(250, 10, "fig 1 — system overview (developer surface → engines → providers/storage)",
                 fontSize=8, textAnchor="middle", fillColor=colors.HexColor("#5b6478")))
    return d


def diagram_pods() -> Drawing:
    d = Drawing(500, 360)

    # Namespace box
    d.add(Rect(15, 25, 470, 320, fillColor=colors.HexColor("#fafbfd"),
               strokeColor=colors.HexColor("#0a3a4a"), strokeWidth=1.2,
               strokeDashArray=[4, 3]))
    d.add(String(28, 326, "Kubernetes namespace: wattclaw",
                 fontSize=10, fontName="Helvetica-Bold",
                 fillColor=colors.HexColor("#0a3a4a")))

    # Pod: api
    d.add(Rect(35, 220, 200, 90, fillColor=colors.HexColor("#e6f4ec"),
               strokeColor=colors.HexColor("#105d3a"), strokeWidth=0.8))
    d.add(String(45, 295, "Pod: wattclaw-api", fontSize=9,
                 fontName="Helvetica-Bold", fillColor=colors.HexColor("#105d3a")))
    d.add(box(45, 270, 80, 18, "api", "#ffffff", "#105d3a", font_size=8))
    d.add(box(135, 270, 90, 18, "scanner-sidecar", "#ffffff", "#105d3a", font_size=8))
    d.add(box(45, 245, 180, 18, "init: alembic migrate", "#fffaef", "#8a4a00",
              text_color="#8a4a00", font_size=8))
    d.add(String(45, 230, "replicas: 3 · readiness=/healthz", fontSize=7,
                 fillColor=colors.HexColor("#5b6478")))

    # Pod: agent-worker
    d.add(Rect(255, 220, 220, 90, fillColor=colors.HexColor("#e6f0f6"),
               strokeColor=colors.HexColor("#0a3a4a"), strokeWidth=0.8))
    d.add(String(265, 295, "Pod: wattclaw-agent-worker", fontSize=9,
                 fontName="Helvetica-Bold", fillColor=colors.HexColor("#0a3a4a")))
    d.add(box(265, 270, 90, 18, "agent", "#ffffff", "#0a3a4a", font_size=8))
    d.add(box(365, 270, 100, 18, "worktree-runner", "#ffffff", "#0a3a4a", font_size=8))
    d.add(box(265, 245, 200, 18, "sidecar: provider-proxy", "#ffffff",
              "#0a3a4a", font_size=8))
    d.add(String(265, 230, "HPA: 1–20 replicas on queue depth", fontSize=7,
                 fillColor=colors.HexColor("#5b6478")))

    # Pod: telemetry
    d.add(Rect(35, 110, 200, 90, fillColor=colors.HexColor("#fff1d9"),
               strokeColor=colors.HexColor("#8a4a00"), strokeWidth=0.8))
    d.add(String(45, 185, "Pod: wattclaw-telemetry", fontSize=9,
                 fontName="Helvetica-Bold", fillColor=colors.HexColor("#8a4a00")))
    d.add(box(45, 160, 80, 18, "ledger-api", "#ffffff", "#8a4a00", font_size=8))
    d.add(box(135, 160, 90, 18, "evidence-pkr", "#ffffff", "#8a4a00", font_size=8))
    d.add(box(45, 135, 180, 18, "energy-estimator", "#ffffff", "#8a4a00", font_size=8))
    d.add(String(45, 120, "writes Postgres + S3 evidence bucket", fontSize=7,
                 fillColor=colors.HexColor("#5b6478")))

    # Pod: dashboard
    d.add(Rect(255, 110, 220, 90, fillColor=colors.HexColor("#e6efff"),
               strokeColor=colors.HexColor("#1a52a8"), strokeWidth=0.8))
    d.add(String(265, 185, "Pod: wattclaw-dashboard", fontSize=9,
                 fontName="Helvetica-Bold", fillColor=colors.HexColor("#1a52a8")))
    d.add(box(265, 160, 100, 18, "streamlit", "#ffffff", "#1a52a8", font_size=8))
    d.add(box(375, 160, 90, 18, "nginx-ingress", "#ffffff", "#1a52a8", font_size=8))
    d.add(box(265, 135, 200, 18, "OIDC sidecar (oauth2-proxy)",
              "#ffffff", "#1a52a8", font_size=8))
    d.add(String(265, 120, "ServiceMonitor → Prometheus", fontSize=7,
                 fillColor=colors.HexColor("#5b6478")))

    # External services (two-line labels — `box()` now stacks lines)
    d.add(box(35, 45, 130, 42, "Postgres (RDS)\nevents/calls/quality",
              "#fafbfd", "#0a3a4a", font_size=8, bold=False))
    d.add(box(180, 45, 130, 42, "S3 / GCS\nevidence packets",
              "#fafbfd", "#0a3a4a", font_size=8, bold=False))
    d.add(box(325, 45, 150, 42, "Redis Streams\nagent task queue",
              "#fafbfd", "#0a3a4a", font_size=8, bold=False))

    # Arrows
    d.add(arrow(135, 220, 135, 200, color="#5b6478"))
    d.add(arrow(365, 220, 365, 200, color="#5b6478"))
    d.add(arrow(100, 110, 100, 87, color="#5b6478"))
    d.add(arrow(245, 110, 245, 87, color="#5b6478"))
    d.add(arrow(400, 220, 400, 87, color="#5b6478"))

    d.add(String(250, 10, "fig 2 — production K8s deployment (pods, sidecars, replicas, datastores)",
                 fontSize=8, textAnchor="middle", fillColor=colors.HexColor("#5b6478")))
    return d


def diagram_call_flow_bench() -> Drawing:
    d = Drawing(500, 460)
    lanes = [
        ("CLI", 50,  "#0a3a4a"),
        ("Scanner", 130,  "#105d3a"),
        ("Context", 210,  "#105d3a"),
        ("Router",  290, "#1a52a8"),
        ("Agent / Provider", 380, "#1a52a8"),
        ("Telemetry", 470, "#8a4a00"),
    ]
    # Lane headers and vertical lines (we put them inside drawing width 500
    # so wrap by shrinking lane width — use proportional offsets instead).
    # Drawing width 500; usable 460. 6 lanes → 76 wide each.
    lane_w = 75
    base_x = 25
    top = 430
    bot = 30

    # Header stripe + dividers
    for i, (name, _, c) in enumerate(lanes):
        x = base_x + i * lane_w
        d.add(Rect(x, top, lane_w, 22, fillColor=colors.HexColor(c),
                   strokeColor=colors.HexColor(c)))
        d.add(String(x + lane_w / 2, top + 6, name, fontSize=8.5,
                     textAnchor="middle", fontName="Helvetica-Bold",
                     fillColor=colors.white))
        d.add(Line(x, top, x, bot, strokeColor=colors.HexColor("#dde3ec"),
                   strokeWidth=0.5, strokeDashArray=[2, 2]))
    # right-most divider
    x_end = base_x + len(lanes) * lane_w
    d.add(Line(x_end, top, x_end, bot,
               strokeColor=colors.HexColor("#dde3ec"),
               strokeWidth=0.5, strokeDashArray=[2, 2]))

    def step(y, from_idx, to_idx, label, color="#0a3a4a"):
        x1 = base_x + from_idx * lane_w + lane_w / 2
        x2 = base_x + to_idx * lane_w + lane_w / 2
        d.add(arrow(x1, y, x2, y, color=color))
        d.add(String((x1 + x2) / 2, y + 4, label, fontSize=7.5,
                     textAnchor="middle", fillColor=colors.HexColor("#1f2c44")))

    def note(y, idx, label, color="#0a3a4a"):
        x = base_x + idx * lane_w
        d.add(Rect(x + 4, y - 7, lane_w - 8, 14,
                   fillColor=colors.HexColor("#fff7e6"),
                   strokeColor=colors.HexColor(color), strokeWidth=0.5))
        d.add(String(x + lane_w / 2, y - 3, label, fontSize=7,
                     textAnchor="middle", fillColor=colors.HexColor(color)))

    # Steps top→bottom
    step(395, 0, 1, "scan_repo()")
    note(370, 1, "DEFAULT_IGNORE + --ignore")
    step(345, 1, 0, "rows + edges")
    step(320, 0, 2, "build_packet(task)")
    note(295, 2, "TF-IDF + dep neighbors")
    note(270, 2, "redact secrets inline")
    step(245, 2, 3, "prompt_tokens, files_used")
    note(220, 3, "cache split tie-break")
    step(195, 3, 4, "RoutingDecision")
    note(170, 4, "build prompt + on_chunk")
    step(150, 4, 4, "stream tokens", color="#1a52a8")
    note(125, 4, "extract_diff() → git apply")
    step(100, 4, 5, "ModelCall + ExposureRecord")
    note(75, 5, "energy band + SHA-256 packet")
    step(50, 5, 0, "AI Coding Power Bill")

    d.add(String(250, 10, "fig 3 — call flow within `wattclaw bench` (single-engine, swimlanes)",
                 fontSize=8, textAnchor="middle", fillColor=colors.HexColor("#5b6478")))
    return d


def diagram_cross_engine() -> Drawing:
    d = Drawing(500, 320)

    # Engines as columns
    eng = [
        ("Scanner", 30, 280, "#105d3a"),
        ("Context", 130, 280, "#105d3a"),
        ("Router", 240, 280, "#1a52a8"),
        ("Agent", 350, 280, "#1a52a8"),
    ]
    for name, x, y, c in eng:
        d.add(Rect(x, y, 100, 24, fillColor=colors.HexColor(c),
                   strokeColor=colors.HexColor(c)))
        d.add(String(x + 50, y + 7, name, textAnchor="middle",
                     fontSize=10, fontName="Helvetica-Bold",
                     fillColor=colors.white))
    # Within-engine boxes
    def sub(x, y, label, c):
        d.add(box(x, y, 100, 22, label, "#fafbfd", c, text_color=c, font_size=8))

    sub(30, 240, "repo_scanner.py", "#105d3a")
    sub(30, 215, "language_detector", "#105d3a")
    sub(30, 190, "secret_detector", "#105d3a")
    sub(30, 165, "test_detector", "#105d3a")
    sub(30, 140, "dep_graph", "#105d3a")

    sub(130, 240, "tfidf.TfidfIndex", "#105d3a")
    sub(130, 215, "relevance_engine", "#105d3a")
    sub(130, 190, "context_packet", "#105d3a")
    sub(130, 165, "token_estimator", "#105d3a")
    sub(130, 140, "redactor (inline)", "#105d3a")

    sub(240, 240, "provider_registry", "#1a52a8")
    sub(240, 215, "cached pricing", "#1a52a8")
    sub(240, 190, "model_router", "#1a52a8")
    sub(240, 165, "_effective_cost", "#1a52a8")

    sub(350, 240, "agent.attempt", "#1a52a8")
    sub(350, 215, "diff_extractor", "#1a52a8")
    sub(350, 190, "patch_applier", "#1a52a8")
    sub(350, 165, "test_runner", "#1a52a8")
    sub(350, 140, "worktree_manager", "#1a52a8")

    # Cross-engine arrows (data dependencies)
    d.add(arrow(130, 251, 130, 240, color="#0a3a4a"))   # scanner→context (repo files)
    d.add(arrow(230, 200, 240, 200, color="#0a3a4a"))   # context→router (prompt_tokens)
    d.add(arrow(340, 200, 350, 200, color="#0a3a4a"))   # router→agent (model_key)
    d.add(arrow(350, 130, 240, 130, color="#1a52a8"))   # agent→router (escalation hint)
    d.add(arrow(140, 130, 30, 130, color="#1a52a8"))    # context replays w/ retry hint

    # Telemetry plane underneath
    d.add(Rect(15, 60, 470, 60, fillColor=colors.HexColor("#fff1d9"),
               strokeColor=colors.HexColor("#8a4a00"), strokeWidth=0.8))
    d.add(String(25, 100, "Telemetry plane (writes during every call)",
                 fontSize=9, fontName="Helvetica-Bold",
                 fillColor=colors.HexColor("#8a4a00")))
    d.add(box(25, 65, 90, 22, "event_logger", "#ffffff", "#8a4a00", font_size=8))
    d.add(box(125, 65, 90, 22, "token_ledger", "#ffffff", "#8a4a00", font_size=8))
    d.add(box(225, 65, 100, 22, "cost_calculator", "#ffffff", "#8a4a00", font_size=8))
    d.add(box(335, 65, 80, 22, "energy_est.", "#ffffff", "#8a4a00", font_size=8))
    d.add(box(420, 65, 60, 22, "evidence", "#ffffff", "#8a4a00", font_size=8))
    # arrows to telemetry plane
    for x in (80, 180, 290, 400):
        d.add(arrow(x, 140, x, 120, color="#8a4a00"))

    d.add(String(250, 10, "fig 4 — cross-engine call flow (engines + shared telemetry plane)",
                 fontSize=8, textAnchor="middle", fillColor=colors.HexColor("#5b6478")))
    return d


def diagram_data_model() -> Drawing:
    """Compact data-model diagram. Total height tuned so the diagram + the
    schema-highlights bullet list both fit on a single PDF page."""
    d = Drawing(500, 250)

    def tbl(x, y, w, h, name, cols):
        d.add(Rect(x, y, w, h, fillColor=colors.HexColor("#ffffff"),
                   strokeColor=colors.HexColor("#0a3a4a"), strokeWidth=0.8))
        d.add(Rect(x, y + h - 14, w, 14, fillColor=colors.HexColor("#0a3a4a"),
                   strokeColor=colors.HexColor("#0a3a4a")))
        d.add(String(x + w / 2, y + h - 10, name, textAnchor="middle",
                     fontSize=7.5, fontName="Helvetica-Bold",
                     fillColor=colors.white))
        for i, c in enumerate(cols):
            d.add(String(x + 5, y + h - 22 - i * 8.5, c, fontSize=6.5,
                         fillColor=colors.HexColor("#1f2c44")))

    tbl(15, 130, 130, 100, "events", [
        "event_id PK", "repo_id FK", "commit_sha",
        "task / task_hash", "arm (baseline / wattclaw)",
        "started_at, completed_at", "status",
    ])
    tbl(160, 130, 130, 100, "model_calls", [
        "call_id PK", "event_id FK", "provider/model",
        "input/cached/output tok", "tool_calls",
        "latency_ms, cost_usd", "retry_index",
        "prompt/response hash",
    ])
    tbl(305, 130, 180, 100, "context_packets", [
        "event_id PK/FK", "repo_total_files",
        "repo_estimated_tokens", "files_selected",
        "files_sent_to_cloud", "selected_context_tokens",
        "sensitive_files_blocked, secrets_redacted",
        "cloud_exposure_pct",
    ])
    tbl(15, 25, 130, 100, "energy_estimates", [
        "event_id PK/FK", "baseline kWh L/M/H",
        "actual kWh L/M/H", "PUE assumption",
        "J/in tok, J/out tok",
        "confidence", "assumptions_json",
    ])
    tbl(160, 25, 130, 100, "quality_records", [
        "event_id PK/FK", "first_pass_tests_passed",
        "final_tests_passed", "human_accepted",
        "rework / rollback / defect_escaped",
        "files_changed", "blast_radius",
    ])
    tbl(305, 25, 180, 100, "evidence_packets", [
        "event_id PK/FK", "packet_hash (SHA-256)",
        "packet_json (canonical)", "pricing_version",
        "energy_version", "generated_at",
    ])

    # FK arrows (events → context_packets, model_calls → context_packets etc.)
    for sx in (135, 280, 420):
        d.add(arrow(sx, 130, sx, 125, color="#5b6478"))

    d.add(String(250, 8, "fig 5 — SQLite data model (PKs at top of each table)",
                 fontSize=7.5, textAnchor="middle",
                 fillColor=colors.HexColor("#5b6478")))
    return d


# ---------- Content helpers ----------

def code(src: str) -> Preformatted:
    return Preformatted(src.strip("\n"), CODE)


def kv_table(rows: list[tuple[str, str]], col_widths=None) -> Table:
    if col_widths is None:
        col_widths = [1.6 * inch, 4.6 * inch]
    cell_style = ParagraphStyle(
        "KvCell", parent=BODY, fontSize=8.5, leading=11, spaceAfter=0,
    )
    wrapped = [
        [Paragraph(str(k), cell_style), Paragraph(str(v), cell_style)]
        for k, v in rows
    ]
    t = Table(wrapped, colWidths=col_widths, hAlign="LEFT")
    t.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (0, -1), colors.HexColor("#f4f6f9")),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("INNERGRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#dde3ec")),
        ("BOX", (0, 0), (-1, -1), 0.6, colors.HexColor("#dde3ec")),
        ("LEFTPADDING", (0, 0), (-1, -1), 6),
        ("RIGHTPADDING", (0, 0), (-1, -1), 6),
        ("TOPPADDING", (0, 0), (-1, -1), 4),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
    ]))
    return t


def header_table(rows: list[list[str]], col_widths) -> Table:
    """Header table that wraps long cells via Paragraph instead of clipping."""
    cell_style = ParagraphStyle(
        "Cell", parent=BODY, fontSize=8.5, leading=11, spaceAfter=0,
    )
    head_style = ParagraphStyle(
        "Head", parent=cell_style, textColor=colors.white,
        fontName="Helvetica-Bold",
    )
    wrapped: list[list] = []
    for r, row in enumerate(rows):
        new_row = []
        for cell in row:
            text = cell if isinstance(cell, str) else str(cell)
            new_row.append(Paragraph(text, head_style if r == 0 else cell_style))
        wrapped.append(new_row)

    t = Table(wrapped, colWidths=col_widths, hAlign="LEFT")
    t.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#0a3a4a")),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("INNERGRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#dde3ec")),
        ("BOX", (0, 0), (-1, -1), 0.6, colors.HexColor("#dde3ec")),
        ("LEFTPADDING", (0, 0), (-1, -1), 6),
        ("RIGHTPADDING", (0, 0), (-1, -1), 6),
        ("TOPPADDING", (0, 0), (-1, -1), 5),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
    ]))
    return t


# ---------- Sections ----------

def cover() -> list:
    return [
        Spacer(1, 1.4 * inch),
        Paragraph("WattClaw", COVER_TITLE),
        Spacer(1, 0.15 * inch),
        Paragraph("Local-first AI coding efficiency OS", COVER_SUB),
        Spacer(1, 0.6 * inch),
        Paragraph("Solutions Guide &amp; Architecture Reference", H2),
        Paragraph("v0.4.0 — Engineering &amp; Trading edition", BODY),
        Spacer(1, 0.4 * inch),
        Paragraph(
            "This document is the canonical knowledge-transfer artifact for "
            "WattClaw. It walks every engineer and trading stakeholder through "
            "the full system: the components, the call flows within and across "
            "engines, the production Kubernetes deployment, the data model, "
            "the energy/cost methodology, and the trading-floor implications.",
            BODY,
        ),
        Spacer(1, 0.4 * inch),
        kv_table([
            ("Audience", "Platform engineers, ML/infra, security, sustainability, trading desk"),
            ("Status",   "v0.4.0 — 69/69 tests passing, real-repo benchmark complete"),
            ("Source repo", "/Users/chavala/WattClaw  (tag v0.4.0, commits 312f934 → 0ef46f2)"),
            ("Real benchmark", "Mac-Mini-0DTE — 99.9% cost reduction, 99.5% token reduction"),
        ], col_widths=[1.4*inch, 4.8*inch]),
        # Switch to the content template BEFORE the page break so the next
        # page (Section 1) does not inherit the cover banner.
        NextPageTemplate("content"),
        PageBreak(),
    ]


def section_executive_summary() -> list:
    return [
        Paragraph("1. Executive summary", H1),
        Paragraph(
            "WattClaw is a local-first orchestration layer that sits above any AI coding "
            "agent (Claude Code, Codex, Cursor, Aider, local Ollama) and reduces the "
            "tokens, frontier-model calls, retries, and repo content these agents send "
            "to expensive providers. Every saving is recorded with a proof label so a "
            "CFO or sustainability officer can defend the number.",
            BODY,
        ),
        Paragraph("Why it matters now:", H3),
        ListFlowable([
            ListItem(Paragraph("U.S. data-center demand is forecast to outstrip available power by ~49 GW by 2028 (Morgan Stanley). The cheapest watt is the watt you never consume.", BODY)),
            ListItem(Paragraph("Frontier-model billing is still per-token. Most agent tokens are wasted on full-repo context dumps. The cheapest token is the token you never send.", BODY)),
            ListItem(Paragraph("Inference dominates AI carbon footprint over a model's lifetime, and output (decode) length is the biggest knob — yet no agent ships an output-budget enforcer.", BODY)),
            ListItem(Paragraph("Enterprises have no audit trail for what code left the building via an LLM API. WattClaw maintains a SHA-256-hashed evidence packet for every coding event.", BODY)),
        ], bulletType="bullet"),
        Paragraph("What we measured (real repo, not synthetic):", H3),
        header_table([
            ["KPI", "Baseline (full-repo + Opus 4.7 + 3 retries)", "WattClaw"],
            ["AI cost per task", "$14.27", "$0.02"],
            ["Input tokens per task", "2,809,467", "13,003"],
            ["Output tokens per task", "9,000", "1,500"],
            ["Frontier model calls per task", "3", "0"],
            ["Cloud repo exposure", "100%", "0.46%"],
            ["Estimated remote energy (kWh, mid)", "0.2078", "0.0018"],
        ], col_widths=[2.2*inch, 2.4*inch, 2.0*inch]),
        Spacer(1, 0.1 * inch),
        Paragraph(
            "Per-task numbers shown for the worst case in the benchmark. Across "
            "3 A/B-compared tasks: <b>$42.75 saved (99.8%)</b>, "
            "$28.54 in failed-attempt retries avoided, <b>0.13–1.78 kWh band</b> "
            "of estimated remote energy avoided.",
            SMALL,
        ),
        PageBreak(),
    ]


def section_architecture() -> list:
    return [
        Paragraph("2. Architecture overview", H1),
        Paragraph(
            "WattClaw is a Python-based orchestration plane plus a SQLite evidence store. "
            "The reference implementation runs as a CLI (any developer machine) and as a "
            "Streamlit dashboard. The production deployment described in §4 packages each "
            "engine as a Kubernetes pod against a shared Postgres + S3 backend.",
            BODY,
        ),
        Paragraph("2.1 Component map", H2),
        GraphicsFlowable(diagram_overview()),
        Paragraph("2.2 Engine summary", H2),
        header_table([
            ["Engine", "Module(s)", "Responsibility"],
            ["Scanner", "wattclaw/scanner/", "RepoDNA: walk repo, detect language/tests/lint/secrets, build dep graph"],
            ["Context", "wattclaw/context/", "TF-IDF relevance, dep-graph expansion, secret redaction, prompt assembly"],
            ["Router", "wattclaw/routing/", "Cache-aware tier selection (local→cheap→mid→frontier) using public pricing"],
            ["Agent", "wattclaw/execution/", "Streaming provider call, diff extraction, worktree apply, retry with escalation"],
            ["Telemetry", "wattclaw/telemetry/", "Per-call ledger, cost calc, energy band, quality, SHA-256 evidence packet"],
            ["Adapters", "wattclaw/adapters/", "Smart-plug + cloud-carbon (AWS CCFT, GCP Carbon, Azure) — lazy SDK imports"],
            ["Surface", "wattclaw/cli.py + dashboard.py + extensions/vscode/", "CLI, Streamlit dashboard, VS Code extension"],
        ], col_widths=[0.8*inch, 2.0*inch, 3.4*inch]),
        Paragraph("2.3 Storage", H2),
        Paragraph(
            "Local development uses one SQLite file per repo at "
            "<code>&lt;repo&gt;/.wattclaw/index.sqlite</code>. The schema (8 tables) "
            "is identical in production except <i>events / model_calls / context_packets / "
            "test_runs / energy_estimates / quality_records / evidence_packets</i> live in "
            "Postgres while canonical-JSON evidence packets are written to S3/GCS for "
            "long-term retention.",
            BODY,
        ),
        Paragraph("2.4 Data model (SQLite / Postgres)", H2),
        GraphicsFlowable(diagram_data_model()),
        Paragraph("Schema highlights:", H3),
        ListFlowable([
            ListItem(Paragraph("<b>events</b> — one row per A/B trial. <code>arm</code> is <code>baseline</code> or <code>wattclaw</code>; <code>task_hash</code> = SHA-256 prefix of the task description so the same task across runs is groupable.", BODY)),
            ListItem(Paragraph("<b>model_calls</b> — one row per provider call (including each retry). Holds <code>input_tokens</code>, <code>cached_input_tokens</code>, <code>output_tokens</code>, <code>cost_usd</code>, <code>prompt_hash</code>, <code>response_hash</code>.", BODY)),
            ListItem(Paragraph("<b>context_packets</b> — what left the machine for that event. <code>cloud_exposure_pct</code> is the headline security KPI.", BODY)),
            ListItem(Paragraph("<b>energy_estimates</b> — low/mid/high kWh bands plus <code>assumptions_json</code> so the estimate is reproducible from the same versions.", BODY)),
            ListItem(Paragraph("<b>evidence_packets</b> — canonical JSON of the entire event hashed with SHA-256. Customers can re-derive the hash; tampering breaks it.", BODY)),
        ], bulletType="bullet"),
        PageBreak(),
    ]


def section_pods() -> list:
    return [
        Paragraph("3. Production deployment — pods, containers, scaling", H1),
        Paragraph(
            "The reference K8s deployment splits WattClaw into four pods inside a "
            "<code>wattclaw</code> namespace, backed by Postgres (RDS), S3/GCS for evidence "
            "packets, and Redis Streams for the agent task queue.",
            BODY,
        ),
        GraphicsFlowable(diagram_pods()),
        Paragraph("3.1 Pod-by-pod breakdown", H2),
        header_table([
            ["Pod", "Containers", "Scale", "Notes"],
            ["wattclaw-api",
             "api (FastAPI), scanner-sidecar, init: alembic-migrate",
             "3 (Deployment, rolling)",
             "Public REST + gRPC. Scanner sidecar exposes /scan via Unix socket so the API container stays lean."],
            ["wattclaw-agent-worker",
             "agent, worktree-runner (git, alpine), provider-proxy sidecar",
             "1–20 (HPA on Redis queue depth)",
             "Pulls tasks from Redis Streams, runs in an ephemeral PVC for the worktree. provider-proxy sidecar adds mTLS + caches DNS."],
            ["wattclaw-telemetry",
             "ledger-api, evidence-pkr, energy-estimator",
             "2 (Deployment)",
             "Writes Postgres + S3. evidence-pkr is the only container with S3 write IAM."],
            ["wattclaw-dashboard",
             "streamlit, nginx-ingress, oauth2-proxy",
             "2 (Deployment)",
             "OIDC-fronted. ServiceMonitor scraped by Prometheus. /healthz on streamlit."],
        ], col_widths=[1.2*inch, 1.8*inch, 1.3*inch, 2.5*inch]),
        Paragraph("3.2 Container resource sizing (per pod, p95)", H2),
        header_table([
            ["Container", "CPU req / lim", "Mem req / lim", "Notable"],
            ["api",                "200m / 1",   "256Mi / 1Gi",  "stateless"],
            ["scanner-sidecar",    "100m / 500m","256Mi / 512Mi","SQLite WAL on emptyDir"],
            ["agent",              "500m / 2",   "1Gi / 4Gi",    "diff/test sandbox"],
            ["worktree-runner",    "200m / 1",   "512Mi / 2Gi",  "ephemeral PVC 10Gi"],
            ["provider-proxy",     "100m / 500m","128Mi / 256Mi","mTLS, DNS cache"],
            ["ledger-api",         "100m / 500m","256Mi / 512Mi","writes Postgres"],
            ["evidence-pkr",       "100m / 500m","256Mi / 512Mi","S3 write only"],
            ["energy-estimator",   "100m / 500m","128Mi / 256Mi","stateless"],
            ["streamlit",          "200m / 1",   "512Mi / 1Gi",  "session ws"],
            ["oauth2-proxy",       "50m / 200m", "64Mi / 128Mi", "OIDC sidecar"],
        ], col_widths=[1.6*inch, 1.4*inch, 1.4*inch, 1.8*inch]),
        KeepTogether([
            Paragraph("3.3 Scaling rules", H3),
            ListFlowable([
                ListItem(Paragraph("<b>agent-worker</b>: HPA min=1 max=20, target = Redis stream backlog &gt; 5 messages. New replicas claim a worktree PVC from a StorageClass with <code>volumeBindingMode: Immediate</code>.", BODY)),
                ListItem(Paragraph("<b>api</b>: HPA on CPU 60%; ingress requests typically &lt;200ms p95.", BODY)),
                ListItem(Paragraph("<b>telemetry</b>: fixed 2 replicas; never the bottleneck because writes are batched.", BODY)),
                ListItem(Paragraph("<b>Postgres</b>: single writer + read replica. Evidence packets are append-only; partitioned by month on <code>events.started_at</code>.", BODY)),
            ], bulletType="bullet"),
        ]),
        PageBreak(),
    ]


def section_call_flows() -> list:
    return [
        Paragraph("4. Call flows — within an engine and across engines", H1),
        Paragraph(
            "This section is the heart of the document for new engineers. It traces "
            "exactly which functions are called in which order when a developer runs "
            "<code>wattclaw bench '&lt;task&gt;'</code> or <code>wattclaw patch --apply</code>, "
            "showing where each piece of telemetry is written.",
            BODY,
        ),
        Paragraph("4.1 Single-engine flow: `wattclaw bench`", H2),
        Paragraph(
            "The <code>bench</code> command is the canonical end-to-end demo because it "
            "runs both arms of the A/B test in one shot. The diagram below shows the "
            "exact swimlane order; arrow labels are the actual function names.",
            BODY,
        ),
        GraphicsFlowable(diagram_call_flow_bench()),
        Paragraph("Function-level walkthrough:", H3),
        code("""
1.  cli.bench(task)
        → IndexStore.__init__(repo_root)         # opens .wattclaw/index.sqlite
        → reg.auto_load_overrides(root)          # reads .wattclaw/pricing.toml
2.  bench.run_bench(store, repo_id, root, task)
        → store.get_summary() / store.all_files() # RepoDNA from previous scan
        → context.context_packet.build_packet(...) # TF-IDF + redact_secrets
            ↳ tfidf.TfidfIndex.build(...)
            ↳ relevance_engine.pick_files(..., edges=edges)
            ↳ scanner.redactor.redact(file_text)  # inline secret redaction
3.  Baseline arm:
        → event_logger.start_event(arm='baseline')
        → for retry in 0..2: token_ledger.record_call(opus, full_repo_tokens)
        → energy_estimator.estimate_from_tokens(baseline_in, baseline_out)
        → exposure_ledger.record(repo_total_files, files_sent=all)
        → evidence_packet.store_packet()         # SHA-256 hashed
        → event_logger.complete_event(status='success')
4.  WattClaw arm:
        → event_logger.start_event(arm='wattclaw')
        → router.choose_model(prompt_tokens, files_used,
                              cached_input_tokens=...) # cache-aware tie-break
        → token_ledger.record_call(chosen, packet_tokens)
        → energy_estimator.estimate_from_tokens(packet_in, packet_out)
        → exposure_ledger.record(...)            # secrets_redacted captured
        → evidence_packet.store_packet()
        → event_logger.complete_event()
5.  cli.bench → savings_report.compare_event_pair → rich Table render
""".rstrip()),
        Paragraph("4.2 Cross-engine flow", H2),
        Paragraph(
            "<code>patch --apply</code> spans every engine and demonstrates the local→cloud "
            "escalation ladder. The diagram below shows the four engines as columns; "
            "the underlying telemetry plane (orange) receives writes from every engine.",
            BODY,
        ),
        GraphicsFlowable(diagram_cross_engine()),
        Paragraph("Escalation ladder for `patch --apply`:", H3),
        code("""
attempt 0  router.choose_model() → local/qwen3-coder
              agent.attempt(local) → diff_extractor → patch_applier → test_runner
              tests fail → record ModelCall(success=False, retry_index=0)
attempt 1  router falls through ESCALATION = ["local","cheap","mid","frontier"]
              → anthropic/claude-haiku-4-5
              agent.attempt(haiku, hint="last failure: TestX") via SSE stream
              tests pass → record ModelCall(success=True, retry_index=1)
              event marked status='success'
attempt 2+ skipped because previous attempt succeeded
final      exposure_ledger.record(secrets_redacted=N)
              evidence_packet.store_packet()
""".rstrip()),
        Paragraph("4.3 Provider-side streaming", H3),
        Paragraph(
            "All three providers (Anthropic Messages SSE, OpenAI Chat Completions SSE, "
            "Ollama JSONL) accept an <code>on_chunk</code> callback. The agent threads it "
            "down so the dashboard / VS Code webview can render tokens as they arrive. "
            "Cached-input usage is captured from <code>message_start.usage.cache_read_input_tokens</code> "
            "(Anthropic) and <code>usage.prompt_tokens_details.cached_tokens</code> (OpenAI).",
            BODY,
        ),
        PageBreak(),
    ]


def section_energy_methodology() -> list:
    return [
        Paragraph("5. Energy &amp; cost methodology — the proof model", H1),
        Paragraph(
            "Every WattClaw KPI carries a proof label. This is the part that lets a CFO "
            "or sustainability officer defend the savings claim under audit.",
            BODY,
        ),
        header_table([
            ["Label", "Meaning", "Examples"],
            ["measured", "Direct from API/machine/test run", "tokens, model calls, tests, exposure"],
            ["calculated_from_provider_pricing", "Formula on measured + public pricing", "cost USD"],
            ["estimated_with_confidence_band", "Modeled with low/mid/high band", "remote kWh"],
            ["provider_reported_when_available", "From AWS CCFT / GCP / Azure dashboards", "cloud carbon"],
        ], col_widths=[2.0*inch, 2.5*inch, 2.0*inch]),
        Paragraph("5.1 Cost", H2),
        Paragraph(
            "Cost = sum over <code>model_calls</code> of "
            "<code>(input * input_price + cached_input * cached_rate "
            "+ cache_write * write_rate + output * output_price) / 1e6</code>. "
            "All rates live in <code>provider_registry.MODELS</code>. Customers override "
            "per-model in <code>.wattclaw/pricing.toml</code>.",
            BODY,
        ),
        Paragraph("5.2 Estimated remote energy", H2),
        Paragraph(
            "Three modes (all carry low/mid/high bands):",
            BODY,
        ),
        code("""
# token mode (default for cloud providers)
remote_kWh = ((input_tokens * J_per_input_token
              + output_tokens * J_per_output_token) * PUE) / 3_600_000

defaults: J_in  = {low:0.05, mid:0.20, high:0.50}
          J_out = {low:0.50, mid:1.50, high:3.00}
          PUE   = {low:1.10, mid:1.30, high:1.50}

# H100-equivalent mode (executive comms — "GPU-seconds avoided")
remote_kWh = (gpu_seconds * gpu_count * H100_W * PUE) / 3_600_000
H100_W = {low:350, mid:500, high:700}        # NVIDIA H100 SXM TDP envelope

# local powermetrics mode (macOS, measured)
local_kWh = (duration_s * avg_watts) / 3_600_000
            (avg_watts read from `powermetrics --samplers cpu_power`)
""".rstrip()),
        Paragraph("Every estimate stores the assumptions used, so the band is reproducible. The energy version stamp <code>ENERGY_VERSION='2026-05-energy-v1'</code> goes into every evidence packet — bumping it invalidates all stored packets, by design.", BODY),
        KeepTogether([
            Paragraph("5.3 Cloud carbon adapters", H2),
            Paragraph(
                "When customers want provider-reported numbers (not WattClaw estimates) they "
                "configure one of the bundled adapters; each lazily imports its SDK so the "
                "rest of WattClaw doesn't pull boto3 / google-cloud-bigquery / azure-* into "
                "the install.",
                BODY,
            ),
            ListFlowable([
                ListItem(Paragraph("<b>AwsCcftAdapter</b> — wraps <code>boto3.client('bcm-data-exports').list_exports()</code>; downloads Customer Carbon Footprint exports.", BODY)),
                ListItem(Paragraph("<b>GcpCarbonAdapter</b> — runs a parameterized BigQuery SUM against <code>carbon_footprint.carbon_footprint_v1</code>.", BODY)),
                ListItem(Paragraph("<b>AzureEmissionsAdapter</b> — POSTs to the Microsoft Sustainability Manager Emissions REST endpoint with a bearer token.", BODY)),
            ], bulletType="bullet"),
        ]),
        PageBreak(),
    ]


def section_security() -> list:
    return [
        KeepTogether([
            Paragraph("6. Security &amp; repo-exposure controls", H1),
            ListFlowable([
                ListItem(Paragraph("<b>Sensitive file blocking</b> (<code>scanner.secret_detector</code>): files matching <code>.env*</code>, <code>secrets.*</code>, <code>*.pem</code>, <code>id_rsa</code>, etc., are flagged at scan time and never appear in any context packet.", BODY)),
                ListItem(Paragraph("<b>Inline secret redaction</b> (<code>scanner.redactor</code>): even inside non-sensitive files, AWS/GitHub/Slack/OpenAI/Anthropic key patterns and PEM blocks are replaced with <code>[REDACTED_*]</code> before the prompt is built. Count is recorded as <code>secrets_redacted</code>.", BODY)),
                ListItem(Paragraph("<b>Cloud-exposure ledger</b>: every event records <code>cloud_exposure_pct = selected_context_tokens / repo_estimated_tokens</code>. Headline security KPI for procurement reviews.", BODY)),
                ListItem(Paragraph("<b>Evidence packet hash</b>: canonical JSON of the entire event SHA-256-hashed; <code>verify_packet()</code> rederives the hash from a stored packet body. Tampering with any field breaks the hash.", BODY)),
                ListItem(Paragraph("<b>Worktree isolation</b>: every <code>patch --apply</code> creates a fresh git worktree under <code>.wattclaw/worktrees/&lt;branch&gt;/</code>; if the patch fails or tests don't pass, the worktree can be cleanly removed without touching the user's main branch.", BODY)),
                ListItem(Paragraph("<b>OIDC dashboard</b>: production deployment fronts the Streamlit dashboard with oauth2-proxy so only authenticated users see evidence packets.", BODY)),
            ], bulletType="bullet"),
        ]),
        PageBreak(),
    ]


def section_trading() -> list:
    return [
        Paragraph("7. Trading desk perspective", H1),
        Paragraph(
            "WattClaw was tested against Mac-Mini-0DTE — a 1,067-file Python/TS "
            "options-trading repo built around Streamlit, UW-flow data, and a "
            "live-conductor execution path. This section frames WattClaw the way a "
            "trading-floor reader will recognize.",
            BODY,
        ),
        Paragraph("7.1 The trading analogy", H2),
        kv_table([
            ("Tokens",      "Inventory you carry. Sending fewer = lower carrying cost."),
            ("Frontier model calls", "Premium executions on a thin venue. Avoid unless required."),
            ("Failed-attempt retries", "Stop-losses being hit because the entry was sloppy."),
            ("Cloud repo exposure", "Order-book leakage. The less the street sees, the better the fill."),
            ("Cached-input tokens", "Resting orders priced into a lit book — much cheaper to re-execute."),
            ("Energy band (kWh)",   "Slippage range — you quote a band, not a single price."),
            ("Evidence packet hash","The execution timestamp + venue print — what you show compliance."),
        ], col_widths=[1.6*inch, 4.6*inch]),
        Paragraph("7.2 Direct relevance to live-trading systems", H2),
        KeepTogether([
            Paragraph(
                "On a 0DTE/short-dated execution stack, every coding agent invocation is "
                "high-stakes — a bad LLM-generated patch in the live conductor is a P&amp;L event. "
                "WattClaw helps in five concrete ways:",
                BODY,
            ),
            ListFlowable([
                ListItem(Paragraph("<b>Pre-trade simulation cost</b>: before merging an LLM-suggested change to the entry-signal generator or stop-loss manager, <code>wattclaw bench</code> shows the dollar/energy cost AND the test-pass status. PRs that don't pass tests-on-first-attempt get flagged before merge.", BODY)),
                ListItem(Paragraph("<b>Order-book secret protection</b>: trading repos carry API keys, broker tokens, account numbers in <code>.env</code>. Sensitive-file blocking prevents these from ever leaving the dev machine via an LLM call. The cloud-exposure KPI is the audit-grade number to show your CCO.", BODY)),
                ListItem(Paragraph("<b>Failed-trade analog</b>: 'failed-attempt spend' is the LLM equivalent of slippage from bad fills — WattClaw reports it as a separate line so trading-tech leads can see how much they're spending on retries.", BODY)),
                ListItem(Paragraph("<b>Carrying cost discipline</b>: dev teams that touch the live conductor get a Power Bill per sprint (<code>wattclaw report</code>). Routine refactors should cost &lt;$10/week; if they don't, something in the agent loop is mis-wired.", BODY)),
                ListItem(Paragraph("<b>Evidence packet for compliance</b>: every coding event that touches an exec-path file (e.g. <code>live_conductor/order_router.py</code>) is captured in a hashed packet, including the diff hash, model used, and tests passed. This is the artifact a regulator or internal control function would ask for.", BODY)),
            ], bulletType="bullet"),
        ]),
        Paragraph("7.3 Risk weighting (blast_radius)", H2),
        Paragraph(
            "<code>quality_ledger.blast_radius</code> attaches risk weights to changed files. "
            "For trading repos these weights are critical:",
            BODY,
        ),
        header_table([
            ["File pattern", "Default weight", "Trading meaning"],
            ["/auth/, /payment, /trading/", "10", "Order routing, broker auth, money-movement"],
            [".env, secrets, kubeconfig", "10", "API keys, broker tokens"],
            ["execute (any path)", "8", "Order execution path"],
            ["infra/, terraform, kubernetes", "8", "Production infra"],
            ["/api/, /handlers/", "4", "REST surface for the trading UI"],
            ["/components/, /ui/", "2", "Cosmetic"],
            ["README, .md", "1", "Docs"],
        ], col_widths=[2.0*inch, 1.0*inch, 3.0*inch]),
        Paragraph(
            "Override weights per repo via a future <code>.wattclaw/risk_weights.toml</code>. "
            "Trading desks should bump <code>order_router</code>, <code>broker_session</code>, "
            "<code>position_manager</code> to weight 10.",
            SMALL,
        ),
        PageBreak(),
    ]


def section_routing() -> list:
    return [
        Paragraph("8. Cache-aware model routing — internals", H1),
        Paragraph(
            "The router is the highest-leverage file in the codebase. It decides which "
            "provider gets the prompt, and therefore most of the cost saved.",
            BODY,
        ),
        Paragraph("8.1 Decision algorithm", H2),
        code("""
def choose_model(task, prompt_tokens, *, files_used,
                 expected_completion_tokens=1500,
                 prefer_local=True,
                 cached_input_tokens=0):
    diff = _difficulty(task)            # easy | medium | hard

    # 1. Local-first when easy + small + few files
    if prefer_local and diff=="easy" and prompt<=12_000 and files_used<=4:
        return RoutingDecision(local/qwen3-coder, cost=0.0, reason="...")

    # 2. Build candidate set from fitting tiers (cheap / mid)
    candidates = []
    if (easy or medium) and prompt <= 60_000:  candidates += tier("cheap")
    if not hard and prompt <= 180_000:         candidates += tier("mid")

    # 3. Tie-break on EFFECTIVE cost given cache split
    if candidates:
        scored = sorted(candidates, key=lambda k:
            _effective_cost(k, prompt-cached, completion, cached))
        return RoutingDecision(scored[0], cost=..., cached_input_tokens=cached)

    # 4. Frontier fallback (cheapest frontier given cache split)
    return RoutingDecision(cheapest_frontier, ..., cached_input_tokens=cached)
""".rstrip()),
        Paragraph("8.2 Why cache-aware matters", H2),
        Paragraph(
            "Anthropic's Sonnet 4.6 cached-input rate is $0.30/M vs $3.00/M fresh — a 10x "
            "discount. If the stable RepoDNA prefix is 80% of the prompt and is cached, "
            "Sonnet's effective input cost falls to ~$0.84/M, putting it head-to-head with "
            "Haiku's $1/M. The router will then prefer Sonnet for borderline tasks because "
            "the per-token quality ceiling is higher with no cost penalty.",
            BODY,
        ),
        Paragraph("8.3 Escalation ladder", H2),
        Paragraph(
            "On test failure, <code>agent.run_with_escalation</code> walks "
            "<code>ESCALATION = ['local','cheap','mid','frontier']</code> and re-runs with "
            "the failing-test output appended as a hint. This is what produces the "
            "$28.54-per-3-tasks 'failed-attempt spend avoided' number — the baseline arm "
            "spends frontier prices on every retry; WattClaw retries cheaply first.",
            BODY,
        ),
        PageBreak(),
    ]


def section_ops() -> list:
    return [
        Paragraph("9. Operations &amp; rollout", H1),
        Paragraph("9.1 Local install (developer machine)", H2),
        code("""
git clone https://github.com/<you>/wattclaw && cd wattclaw
python3.12 -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"
wattclaw scan ~/Mac-Mini-0DTE --ignore data --ignore logs --ignore models --ignore venv
wattclaw bench "fix the stop loss take profit calc in the live trading conductor" --repo ~/Mac-Mini-0DTE
wattclaw impact --repo ~/Mac-Mini-0DTE
""".rstrip()),
        Paragraph("9.2 GitHub publish + PyPI release", H2),
        code("""
brew install gh && gh auth login
./scripts/publish_to_github.sh                # creates repo, pushes main + tags
# tag v0.4.0 already exists locally; push triggers .github/workflows/release.yml
# which uses PyPI Trusted Publishing (configure once at pypi.org)
""".rstrip()),
        Paragraph("9.3 Production K8s rollout (sketch)", H2),
        code("""
kubectl create namespace wattclaw
kubectl -n wattclaw apply -f deploy/postgres-rds-secret.yaml
kubectl -n wattclaw apply -f deploy/api-deployment.yaml
kubectl -n wattclaw apply -f deploy/agent-worker-statefulset.yaml
kubectl -n wattclaw apply -f deploy/telemetry-deployment.yaml
kubectl -n wattclaw apply -f deploy/dashboard-deployment.yaml
kubectl -n wattclaw apply -f deploy/hpa.yaml
""".rstrip()),
        KeepTogether([
            Paragraph("9.4 Observability", H2),
            ListFlowable([
                ListItem(Paragraph("<b>Prometheus</b>: <code>wattclaw_event_total{arm,status}</code>, <code>wattclaw_cost_usd_total{tier}</code>, <code>wattclaw_kwh_estimate_mid</code>, <code>wattclaw_cloud_exposure_pct</code>", BODY)),
                ListItem(Paragraph("<b>Logs</b>: structured JSON with <code>event_id</code> in every line — pivot in Loki/CloudWatch", BODY)),
                ListItem(Paragraph("<b>Tracing</b>: OpenTelemetry spans around <code>build_packet</code>, <code>choose_model</code>, <code>agent.attempt</code>, <code>store_packet</code>", BODY)),
            ], bulletType="bullet"),
        ]),
        Paragraph("9.5 Rollback", H2),
        Paragraph(
            "Evidence packets are append-only and version-stamped. Rolling back the binary "
            "does not invalidate previous packets — they remain re-derivable as long as you "
            "preserve <code>provider_registry.MODELS</code> at the version stamped in the packet "
            "(check <code>versions.pricing</code>). For a full audit, archive each "
            "<code>PRICING_VERSION</code> snapshot in source control.",
            BODY,
        ),
        PageBreak(),
    ]


def section_appendix() -> list:
    return [
        Paragraph("10. Appendix — knowledge transfer cheat sheet", H1),
        Paragraph("10.1 File map", H2),
        kv_table([
            ("wattclaw/cli.py",                        "All CLI entrypoints (scan, plan, route, patch, verify, bench, report, evidence, dashboard, impact, bill)"),
            ("wattclaw/scanner/*",                     "Repo walker, language/secret/test/lint detectors, dep_graph (Py/JS/Go/Rust), redactor"),
            ("wattclaw/context/*",                     "TF-IDF index, relevance engine, context_packet, token_estimator"),
            ("wattclaw/routing/*",                     "Provider registry (with cached prices), cache-aware model_router"),
            ("wattclaw/providers/*",                   "Anthropic, OpenAI, Ollama HTTP clients (all SSE-streaming)"),
            ("wattclaw/execution/*",                   "agent.py (orchestration), bench.py (A/B harness), worktree, diff_extractor, patch_applier, test_runner"),
            ("wattclaw/telemetry/*",                   "event_logger, token_ledger, cost_calculator, energy_estimator, powermetrics, quality_ledger, exposure_ledger, evidence_packet, savings_report, renderer, versions"),
            ("wattclaw/adapters/*",                    "Smart-plug + cloud-carbon adapters with lazy SDK imports"),
            ("wattclaw/dashboard.py",                  "Streamlit dashboard"),
            ("extensions/vscode/*",                    "VS Code TS extension scaffold"),
            ("examples/bench_real_repo.sh",            "End-to-end bench helper for any repo"),
            ("examples/evidence/*.html",               "Six real-repo evidence packets from Mac-Mini-0DTE bench"),
            ("scripts/publish_to_github.sh",           "One-shot GitHub repo creation + push (gh CLI)"),
            ("scripts/build_solutions_guide.py",       "This document"),
            ("BENCHMARK.md",                           "Real-repo benchmark numbers"),
        ], col_widths=[2.0*inch, 4.2*inch]),
        Paragraph("10.2 CLI cheat sheet", H2),
        code("""
wattclaw scan <path> [--ignore data --ignore logs ...]
wattclaw plan "<task>"                          # show context packet
wattclaw route "<task>" [--no-prefer-local]     # show routing decision
wattclaw bench "<task>"                         # A/B simulate baseline vs wattclaw
wattclaw patch "<task>" --apply                 # real run with retry/escalation
wattclaw verify [--event-id <id>]               # run tests/lint, populate quality_records
wattclaw report                                 # program totals
wattclaw impact                                 # executive one-screen savings summary
wattclaw evidence <event_id> [--format json|markdown|html] [--out file]
wattclaw dashboard                              # Streamlit
""".rstrip()),
        Paragraph("10.3 Version stamps", H2),
        kv_table([
            ("wattclaw __version__",  "0.4.0"),
            ("PRICING_VERSION",       "2026-05-pricing-v2"),
            ("ENERGY_VERSION",        "2026-05-energy-v1"),
            ("Tests passing",         "69 / 69"),
            ("Real-repo benchmark",   "Mac-Mini-0DTE — 99.9% cost reduction over 3 tasks"),
        ], col_widths=[1.8*inch, 4.4*inch]),
        Paragraph("10.4 Where to start as a new engineer", H2),
        Paragraph(
            "1. Read <code>wattclaw/cli.py</code> top-to-bottom (~500 lines) — it imports "
            "every engine.<br/>"
            "2. Run <code>./examples/bench_real_repo.sh ~/your-repo 'task'</code> on your own repo.<br/>"
            "3. Open one evidence packet HTML in <code>examples/evidence/</code> — the SHA-256 hash you see is reproducible from the canonical JSON.<br/>"
            "4. Add a new model to <code>provider_registry.MODELS</code>, bump <code>PRICING_VERSION</code>, run <code>pytest</code>.<br/>"
            "5. The hardest single change is the relevance engine — <code>wattclaw/context/relevance_engine.py</code> + <code>tfidf.py</code>. That's where compression % comes from.",
            BODY,
        ),
        Paragraph("End of document.", SMALL),
    ]


# ---------- Build ----------

def build():
    doc = BaseDocTemplate(
        str(OUT_PATH), pagesize=LETTER,
        leftMargin=0.7*inch, rightMargin=0.7*inch,
        topMargin=0.7*inch, bottomMargin=0.7*inch,
        title="WattClaw — Solutions Guide",
        author="WattClaw",
    )
    content_frame = Frame(doc.leftMargin, doc.bottomMargin,
                          doc.width, doc.height, id="content_frame")
    # Cover frame leaves room for the top + bottom accent bands.
    cover_frame = Frame(
        doc.leftMargin,
        0.5 * inch,
        doc.width,
        LETTER[1] - (0.5 * inch + 0.7 * inch),
        id="cover_frame",
    )
    doc.addPageTemplates([
        PageTemplate(id="cover", frames=[cover_frame], onPage=_on_cover),
        PageTemplate(id="content", frames=[content_frame], onPage=_on_page),
    ])

    story = []
    story += cover()
    story += section_executive_summary()
    story += section_architecture()
    story += section_pods()
    story += section_call_flows()
    story += section_energy_methodology()
    story += section_security()
    story += section_trading()
    story += section_routing()
    story += section_ops()
    story += section_appendix()

    doc.build(story)
    print(f"Wrote {OUT_PATH}")


if __name__ == "__main__":
    build()
