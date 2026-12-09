"""Render 1920x1080 PNG slides and MP4 terminal replay visuals from committed results.

Zero Cloud calls and zero network calls. Reads committed result files in results/
and generates clean 1920x1080 assets for the demo video in results/demo_assets/.
"""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Any

import matplotlib
import numpy as np

matplotlib.use("Agg")
import matplotlib.patches as mpatches
import matplotlib.pyplot as plt

WIDTH_PX = 1920
HEIGHT_PX = 1080
DPI = 120
FIGSIZE = (WIDTH_PX / DPI, HEIGHT_PX / DPI)

BG = "#0d1117"
PANEL = "#161b22"
BORDER = "#30363d"
TEXT = "#e6edf3"
MUTED = "#8b949e"
BLUE = "#58a6ff"
GREEN = "#3fb950"
ORANGE = "#d29922"
RED = "#f85149"
PURPLE = "#bc8cff"


def _new_fig() -> tuple[Any, Any]:
    fig = plt.figure(figsize=FIGSIZE, dpi=DPI, facecolor=BG)
    ax = fig.add_axes([0.0, 0.0, 1.0, 1.0], facecolor=BG)
    ax.set_xlim(0, 1)
    ax.set_ylim(0, 1)
    ax.axis("off")
    return fig, ax


def _header(ax: Any, tag: str, title: str, subtitle: str) -> None:
    ax.text(0.05, 0.93, tag.upper(), color=BLUE, fontsize=13.5, fontweight="bold", family="monospace")
    ax.text(0.05, 0.87, title, color=TEXT, fontsize=23, fontweight="bold")
    ax.text(0.05, 0.825, subtitle, color=MUTED, fontsize=13.5)
    ax.plot([0.05, 0.95], [0.80, 0.80], color=BORDER, linewidth=1.5)


def _footer(ax: Any, source: str) -> None:
    ax.plot([0.05, 0.95], [0.06, 0.06], color=BORDER, linewidth=1.0)
    ax.text(0.05, 0.03, f"Source: {source}", color=MUTED, fontsize=11, family="monospace")
    ax.text(0.95, 0.03, "Remember the Attacker | ContextCon Challenge 03", color=MUTED, fontsize=11, ha="right")


def _card(ax: Any, x: float, y: float, w: float, h: float, edge: str = BORDER) -> None:
    patch = mpatches.FancyBboxPatch(
        (x, y),
        w,
        h,
        boxstyle="round,pad=0.01,rounding_size=0.015",
        facecolor=PANEL,
        edgecolor=edge,
        linewidth=1.8,
    )
    ax.add_patch(patch)


def render_01_problem(out_dir: Path) -> Path:
    fig, ax = _new_fig()
    _header(
        ax,
        "01 / The Problem",
        "Remember the Attacker: An Attacker That Reacts to Its Own Blocks",
        "Testing shared behavioral memory in Meko when account takeover rings rotate identifiers or change playbooks",
    )

    _card(ax, 0.05, 0.36, 0.43, 0.38, edge=RED)
    ax.text(0.075, 0.69, "Why Static Blocklists Fail", color=RED, fontsize=20, fontweight="bold")
    bullets_left = [
        "1. Bank blocks a bad IP, device, phone, or mule payee.",
        "2. Attacker rotates every identifier on the very next round.",
        "3. Exact-key table misses 91.1% of rotated attacks (Arm C: 0.089).",
        "4. Unseen MFA prompt fatigue bypasses exact tables completely (0.000).",
    ]
    for idx, line in enumerate(bullets_left):
        ax.text(0.075, 0.61 - idx * 0.065, line, color=TEXT, fontsize=15)

    _card(ax, 0.52, 0.36, 0.43, 0.38, edge=GREEN)
    ax.text(0.545, 0.69, "The Evaluation Arena (Synthetic, Controlled)", color=GREEN, fontsize=20, fontweight="bold")
    bullets_right = [
        "300 customers, ~2,000 events/world, 12 attacks/world, zero labels.",
        "4 rule detectors: Login, Device, Support, Transaction.",
        "Delayed Analyst (25-event lag) promotes confirmed patterns to Meko.",
        "30 sealed worlds (freeze-v2): 360 attacks + 150 unseen mfa_fatigue.",
    ]
    for idx, line in enumerate(bullets_right):
        ax.text(0.545, 0.61 - idx * 0.065, line, color=TEXT, fontsize=15)

    _card(ax, 0.05, 0.12, 0.90, 0.18, edge=BLUE)
    ax.text(0.075, 0.24, "Core Question", color=BLUE, fontsize=18, fontweight="bold")
    ax.text(
        0.075,
        0.165,
        "Does shared Meko behavioral memory keep catching takeovers after identifier rotation and unseen attack families,\n"
        "at <= 1.0 benign step-up per 100 benign accounts (measured FAR: 0.00 across all 4 arms)?",
        color=TEXT,
        fontsize=15,
    )

    _footer(ax, "results/sealed_summary.md (freeze-v2), src/rta/generator.py")
    out = out_dir / "01_problem_hook.png"
    fig.savefig(out, dpi=DPI, facecolor=BG)
    plt.close(fig)
    return out


def render_02_four_arms(out_dir: Path) -> Path:
    fig, ax = _new_fig()
    _header(
        ax,
        "02 / Architecture",
        "Four Architectures on Byte-Identical Paired Streams",
        "Same 4 rule detectors, same score gates (write >= 2, read >= 1), same 25-event delayed Analyst, arm-isolated datapacks",
    )

    arms = [
        (
            "Arm A: Shared Meko",
            BLUE,
            [
                "Shared signals + patterns datapacks",
                "Promoted Collective Memory patterns",
                "Knowledge Base playbooks on BLOCK",
                "Decision traces (STEP_UP & BLOCK)",
                "No SQL entity table",
            ],
        ),
        (
            "Arm B: Isolated Meko",
            ORANGE,
            [
                "4 separate per-detector datapacks",
                "Login / Device / Support / Tx siloed",
                "No cross-agent signal sharing",
                "Tests whether sharing matters",
                "No SQL entity table",
            ],
        ),
        (
            "Arm C: Table-Only SQLite",
            RED,
            [
                "Exact-key EntityStore (SQLite)",
                "Confirmed-bad IP, device, phone, payee",
                "Zero Meko memory or playbooks",
                "Strong on exact identifier reuse",
                "Blind to rotated IDs & new families",
            ],
        ),
        (
            "Arm D: Hybrid Postgres + Meko",
            PURPLE,
            [
                "Postgres EntityStore (local stand-in)",
                "Plus Arm A shared Meko patterns",
                "Real AMP Postgres tested on SQL half",
                "Arm-isolated d-patterns datapack",
                "Tests if SQL adds recall over Meko",
            ],
        ),
    ]

    for i, (title, color, lines) in enumerate(arms):
        x = 0.05 + i * 0.232
        _card(ax, x, 0.20, 0.215, 0.54, edge=color)
        ax.text(x + 0.015, 0.69, title, color=color, fontsize=16, fontweight="bold")
        ax.plot([x + 0.012, x + 0.203], [0.665, 0.665], color=BORDER, linewidth=1.0)
        for j, line in enumerate(lines):
            ax.text(x + 0.015, 0.60 - j * 0.075, f"- {line}", color=TEXT, fontsize=12.5)

    _card(ax, 0.05, 0.09, 0.90, 0.08, edge=BORDER)
    ax.text(
        0.50,
        0.13,
        "Zero label leakage enforced by automated tests | Opaque event IDs (ev_seed_seq) | Calibrated FAR guardrail <= 1.0 benign step-up / 100 accounts",
        color=MUTED,
        fontsize=13,
        ha="center",
        va="center",
        family="monospace",
    )

    _footer(ax, "docs/ARCHITECTURE.md, src/rta/arms.py, results/sealed_summary.md")
    out = out_dir / "02_four_arms.png"
    fig.savefig(out, dpi=DPI, facecolor=BG)
    plt.close(fig)
    return out


def _draw_replay_frame(step: int) -> Any:
    fig, ax = _new_fig()
    _header(
        ax,
        "03 / Live Adaptive Replay (Sealed Seed 101)",
        "Shared Meko Catches a Rotated-Identifier Attacker After SQLite Fails",
        "Same seeded bandit attacker reacting to blocks across 6 rounds (results/sealed_summary.md, Section 5)",
    )

    # Left terminal: Arm C (SQLite table-only)
    _card(ax, 0.05, 0.12, 0.43, 0.63, edge=RED)
    ax.text(0.07, 0.71, "$ replay --arm C (SQLite Table Only) --seed 101", color=RED, fontsize=13.5, family="monospace", fontweight="bold")
    left_lines = [
        (1, "Round 0 | tactic=identifier_reuse | ip=198.51.100.12", TEXT),
        (1, "  [TX] SQL hit confirmed_bad_ip -> BLOCK (score 5.50)", GREEN),
        (2, "Round 1 | Attacker sees BLOCK -> pivots to ROTATION", ORANGE),
        (2, "  New IP 203.0.113.44 | New device | New payee", MUTED),
        (3, "  [LOGIN] unfamiliar IP (+1.0) | SQL hits: 0", TEXT),
        (3, "  [DEVICE] new device enroll (+1.0) | SQL hits: 0", TEXT),
        (4, "  [TX] new payee + $4,800 transfer | SQL hits: 0", TEXT),
        (4, "  [TX] composite=2.00 < 3.80 -> ALLOW (MISSED!)", RED),
        (5, "Rounds 1..5 | Attacker keeps rotating -> recovers in 1 round", RED),
        (5, "FINAL (seed 101): Catch Rate 0.250 | Cross-play vs C: 0.167", RED),
    ]
    y = 0.655
    for req_step, line, col in left_lines:
        if step >= req_step:
            ax.text(0.07, y, line, color=col, fontsize=12.5, family="monospace")
        y -= 0.052

    # Right terminal: Arm A (Shared Meko)
    _card(ax, 0.52, 0.12, 0.43, 0.63, edge=GREEN)
    ax.text(0.54, 0.71, "$ replay --arm A (Shared Meko) --seed 101", color=GREEN, fontsize=13.5, family="monospace", fontweight="bold")
    right_lines = [
        (1, "Round 0 | Analyst promotes confirmed pattern to Meko:", BLUE),
        (1, "  'unfamiliar IP -> new device -> rapid payee -> large tx'", MUTED),
        (2, "Round 1 | Attacker rotates ALL IDs (new IP, dev, payee)", ORANGE),
        (2, "  Exact-ID matches: 0 (brand-new infrastructure)", MUTED),
        (3, "  [LOGIN + DEVICE] short risk notes -> rta-signals", TEXT),
        (3, "  [TX] queries Meko patterns -> behavioral match (+2.20)", BLUE),
        (4, "  [TX] local=2.00 + cross-det=1.40 + pattern=2.20 = 5.60", GREEN),
        (4, "  [TX] score 5.60 >= 4.60 -> BLOCK + KB playbook trace", GREEN),
        (5, "Rounds 1..5 | Rotates IDs & shifts behavior -> still caught", GREEN),
        (5, "FINAL (seed 101): Catch Rate 1.000 | 6 rounds censored", GREEN),
    ]
    y = 0.655
    for req_step, line, col in right_lines:
        if step >= req_step:
            ax.text(0.54, y, line, color=col, fontsize=12.5, family="monospace")
        y -= 0.052

    _footer(ax, "results/sealed_summary.md Section 5 (seed 101 adaptive & cross-play), results/decision_walkthroughs.md")
    return fig


def render_03_rotated_replay(out_dir: Path) -> tuple[Path, Path | None]:
    png_out = out_dir / "03_rotated_replay.png"
    final_fig = _draw_replay_frame(step=5)
    final_fig.savefig(png_out, dpi=DPI, facecolor=BG)
    plt.close(final_fig)

    ffmpeg_bin = shutil.which("ffmpeg")
    if not ffmpeg_bin:
        return png_out, None

    mp4_out = out_dir / "03_rotated_replay.mp4"
    with tempfile.TemporaryDirectory() as tmp:
        tmp_dir = Path(tmp)
        frame_idx = 0
        # 5 steps, hold each step for 2.5s (10s total at 2 fps, final step held 4s)
        durations = [(1, 4), (2, 4), (3, 4), (4, 5), (5, 7)]
        for step, repeats in durations:
            fig = _draw_replay_frame(step=step)
            step_png = tmp_dir / f"step_{step}.png"
            fig.savefig(step_png, dpi=DPI, facecolor=BG)
            plt.close(fig)
            for _ in range(repeats):
                shutil.copyfile(step_png, tmp_dir / f"frame_{frame_idx:03d}.png")
                frame_idx += 1

        subprocess.run(
            [
                ffmpeg_bin,
                "-y",
                "-framerate",
                "2",
                "-i",
                str(tmp_dir / "frame_%03d.png"),
                "-c:v",
                "libx264",
                "-pix_fmt",
                "yuv420p",
                "-r",
                "24",
                "-movflags",
                "+faststart",
                str(mp4_out),
            ],
            check=True,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
    return png_out, mp4_out


def render_04_sealed_headline(out_dir: Path, f6_json: dict[str, Any]) -> Path:
    fig = plt.figure(figsize=FIGSIZE, dpi=DPI, facecolor=BG)
    bg_ax = fig.add_axes([0.0, 0.0, 1.0, 1.0], facecolor=BG)
    bg_ax.set_xlim(0, 1)
    bg_ax.set_ylim(0, 1)
    bg_ax.axis("off")
    _header(
        bg_ax,
        "04 / Sealed Headline Results (freeze-v2, Seeds 101..130, n=30)",
        "Shared Meko Beats Isolated Meko and SQLite on Rotated & Unseen Attacks",
        "360 attacks + 150 unseen mfa_fatigue incidents | All 4 arms at 0.00 benign step-ups / 100 benign accounts",
    )

    # Bar chart on left/top
    ax = fig.add_axes([0.07, 0.24, 0.56, 0.50], facecolor=PANEL)
    slices = ["Overall\nRecall", "Reuse\n(H1)", "Rotation\n(H2)", "Unseen\nmfa_fatigue"]
    x = np.arange(len(slices))
    w = 0.19

    arms_data = [
        ("Arm A (Shared Meko)", [0.933, 0.733, 1.000, 1.000], BLUE),
        ("Arm B (Isolated Meko)", [0.531, 0.256, 0.622, 0.833], ORANGE),
        ("Arm C (SQLite Table)", [0.250, 0.733, 0.089, 0.000], RED),
        ("Arm D (Local Postgres + Meko)", [0.933, 0.733, 1.000, 1.000], PURPLE),
    ]

    for idx, (label, vals, col) in enumerate(arms_data):
        bars = ax.bar(x + (idx - 1.5) * w, vals, width=w, label=label, color=col, edgecolor=BG, linewidth=0.8)
        for b, v in zip(bars, vals, strict=True):
            ax.text(
                b.get_x() + b.get_width() / 2,
                v + 0.018,
                f"{v:.2f}",
                ha="center",
                va="bottom",
                color=TEXT,
                fontsize=9.5,
                fontweight="bold",
            )

    ax.set_ylim(0, 1.25)
    ax.set_xticks(x)
    ax.set_xticklabels(slices, color=TEXT, fontsize=12, fontweight="bold")
    ax.tick_params(axis="y", colors=MUTED, labelsize=11)
    ax.set_ylabel("Recall (30-seed mean)", color=TEXT, fontsize=12)
    ax.grid(axis="y", color=BORDER, linestyle="--", alpha=0.5)
    for spine in ax.spines.values():
        spine.set_color(BORDER)
    ax.legend(loc="upper center", ncol=2, frameon=True, facecolor=BG, edgecolor=BORDER, labelcolor=TEXT, fontsize=9.5)

    # Key callouts on right
    _card(bg_ax, 0.66, 0.44, 0.29, 0.30, edge=GREEN)
    bg_ax.text(0.68, 0.695, "Paired 95% CIs (n=30)", color=GREEN, fontsize=16, fontweight="bold")
    ci_lines = [
        "H2 Rotation (A - C):  +0.911 [0.881, 0.941]",
        "H2 mfa_fatigue (A-C): +1.000 [1.000, 1.000]",
        "Shared vs Iso (A-B):  +0.167 [0.113, 0.220]",
        "H1 Reuse (A - C):      0.000 (exact tie)",
        "Cross-agent catches:   9.20 / 12 per world",
        "Benign step-ups/100:   0.00 on all 4 arms",
    ]
    for i, line in enumerate(ci_lines):
        bg_ax.text(0.68, 0.645 - i * 0.036, line, color=TEXT, fontsize=11.5, family="monospace")

    # F6 post-hoc stress card
    a40 = f6_json["arms"]["A_040"]
    _card(bg_ax, 0.66, 0.14, 0.29, 0.26, edge=BLUE)
    bg_ax.text(0.68, 0.355, "Post-Hoc Search-Miss Stress (F6)", color=BLUE, fontsize=15, fontweight="bold")
    stress_lines = [
        "Arm A, 40% of ALL Meko searches dropped:",
        f"  Overall:      {a40['overall']['mean']:.3f} [{a40['overall']['ci_low']:.3f}, {a40['overall']['ci_high']:.3f}]",
        f"  Rotation:     {a40['rotation']['mean']:.3f} [{a40['rotation']['ci_low']:.3f}, {a40['rotation']['ci_high']:.3f}]",
        f"  mfa_fatigue:  {a40['heldout']['mean']:.3f} [{a40['heldout']['ci_low']:.3f}, {a40['heldout']['ci_high']:.3f}]",
        "  FAR / 100:    0.000",
    ]
    for i, line in enumerate(stress_lines):
        bg_ax.text(0.68, 0.305 - i * 0.035, line, color=TEXT, fontsize=11.5, family="monospace")

    bg_ax.text(
        0.07,
        0.10,
        "Note: freeze-v2 headline numbers reproduce from tag freeze-v2 (f8c73f6).",
        color=MUTED,
        fontsize=11.5,
        family="monospace",
    )

    _footer(bg_ax, "results/sealed_summary.md (freeze-v2), results/sealed_miss_sensitivity.json")
    out = out_dir / "04_sealed_headline.png"
    fig.savefig(out, dpi=DPI, facecolor=BG)
    plt.close(fig)
    return out


def render_05_honest_limits(out_dir: Path, g4_json: dict[str, Any]) -> Path:
    fig = plt.figure(figsize=FIGSIZE, dpi=DPI, facecolor=BG)
    bg_ax = fig.add_axes([0.0, 0.0, 1.0, 1.0], facecolor=BG)
    bg_ax.set_xlim(0, 1)
    bg_ax.set_ylim(0, 1)
    bg_ax.axis("off")
    _header(
        bg_ax,
        "05 / Honest Limits & Weight Sensitivity",
        "Meko-Only Arm A Matches Hybrid Arm D Once Exact-ID Weights Are Equal",
        "Secondary quiet-reuse slice (freeze-v3, seeds 201..230, n=30) + reproducible +3.5 weight sensitivity",
    )

    g4_qr = g4_json["metrics"]["quiet_reuse_recall"]["mean"]
    g4_ov = g4_json["metrics"]["overall_recall"]["mean"]

    ax = fig.add_axes([0.07, 0.22, 0.48, 0.52], facecolor=PANEL)
    cats = ["Quiet Reuse\nRecall", "Overall\nRecall"]
    x = np.arange(len(cats))
    w = 0.24

    series = [
        ("Arm A (frozen +2.0 boost)", [0.000, 0.511], ORANGE),
        ("Arm D (SQL +3.5 + Meko)", [1.000, 0.928], PURPLE),
        ("Arm A (equalized +3.5 boost)", [g4_qr, g4_ov], GREEN),
    ]
    for idx, (label, vals, col) in enumerate(series):
        bars = ax.bar(x + (idx - 1) * w, vals, width=w, label=label, color=col, edgecolor=BG)
        for b, v in zip(bars, vals, strict=True):
            ax.text(
                b.get_x() + b.get_width() / 2,
                v + 0.02,
                f"{v:.3f}",
                ha="center",
                va="bottom",
                color=TEXT,
                fontsize=12,
                fontweight="bold",
            )

    ax.set_ylim(0, 1.15)
    ax.set_xticks(x)
    ax.set_xticklabels(cats, color=TEXT, fontsize=13, fontweight="bold")
    ax.tick_params(axis="y", colors=MUTED, labelsize=11)
    ax.set_ylabel("Recall (30-seed mean, seeds 201..230)", color=TEXT, fontsize=12)
    ax.grid(axis="y", color=BORDER, linestyle="--", alpha=0.5)
    for spine in ax.spines.values():
        spine.set_color(BORDER)
    ax.legend(loc="upper left", frameon=True, facecolor=BG, edgecolor=BORDER, labelcolor=TEXT, fontsize=10.5)

    _card(bg_ax, 0.58, 0.14, 0.37, 0.60, edge=ORANGE)
    bg_ax.text(0.60, 0.69, "What These Experiments Do & Don't Show", color=ORANGE, fontsize=17, fontweight="bold")
    notes = [
        ("1. Synthetic data:", "Author-written attacks test the memory mechanism,\nnot production banking fraud telemetry."),
        ("2. Why Arm D won quiet-reuse:", "Only under frozen weights: Arm A hit +2.0 + local 1\n= 3.0 < 3.8 threshold, while SQL scored 5.5."),
        ("3. Equalized weights (+3.5):", f"Meko-only Arm A jumps to {g4_qr:.3f} quiet-reuse and\n{g4_ov:.3f} overall (at 0.00 FAR), matching Arm D (0.928)."),
        ("4. Untested SQL properties:", "Determinism, auditability, quota cost, and latency\nwere not measured head to head vs Meko."),
        ("5. Zero paid LLMs:", "All Analyst summaries and walkthroughs use\ndeterministic templates (ANALYST_LLM=off)."),
    ]
    y = 0.625
    for head, body in notes:
        bg_ax.text(0.60, y, head, color=BLUE, fontsize=13, fontweight="bold")
        bg_ax.text(0.60, y - 0.045, body, color=TEXT, fontsize=12)
        y -= 0.105

    _footer(bg_ax, "results/quiet_reuse_summary.md, results/quiet_reuse_weight_sensitivity.json")
    out = out_dir / "05_honest_limits.png"
    fig.savefig(out, dpi=DPI, facecolor=BG)
    plt.close(fig)
    return out


def render_06_cloud_and_amp(
    out_dir: Path,
    parity_report: dict[str, Any],
    usage_json: dict[str, Any],
    timings_raw: list[list[Any]],
) -> Path:
    fig = plt.figure(figsize=FIGSIZE, dpi=DPI, facecolor=BG)
    bg_ax = fig.add_axes([0.0, 0.0, 1.0, 1.0], facecolor=BG)
    bg_ax.set_xlim(0, 1)
    bg_ax.set_ylim(0, 1)
    bg_ax.axis("off")
    _header(
        bg_ax,
        "06 / Live Cloud Parity & Real AMP Postgres Runs",
        "Kill-Check 3 Passed (0.45% Disagreement) + 30-Seed Real AMP Postgres Run",
        "Client-side measurements including network | Zero Cloud calls made by this asset renderer",
    )

    # Compute tool medians and p95s from live_call_timings.json
    by_tool: dict[str, list[float]] = {}
    for tool_name, secs, ok in timings_raw:
        if ok:
            by_tool.setdefault(str(tool_name), []).append(float(secs) * 1000.0)

    ordered = [
        "context_search",
        "memory_search",
        "memory_get_by_id",
        "datapack_create",
        "knowledgebase_search",
        "memory_add",
        "conversation_add_message",
        "conversation_create",
        "knowledgebase_upload_document",
        "memory_promote",
        "knowledgebase_document_status",
    ]
    tools = [t for t in ordered if t in by_tool]
    medians = [float(np.median(by_tool[t])) for t in tools]
    p95s = [float(np.percentile(by_tool[t], 95)) for t in tools]

    ax = fig.add_axes([0.21, 0.14, 0.38, 0.60], facecolor=PANEL)
    y_pos = np.arange(len(tools))
    ax.barh(y_pos + 0.18, medians, height=0.34, color=BLUE, label="Median (ms)")
    ax.barh(y_pos - 0.18, p95s, height=0.34, color=ORANGE, alpha=0.85, label="p95 (ms)")
    for yp, med in zip(y_pos, medians, strict=True):
        ax.text(med + 25, yp + 0.18, f"{med:.0f} ms", color=TEXT, va="center", fontsize=9.5)

    ax.set_yticks(y_pos)
    ax.set_yticklabels([f"{t} (n={len(by_tool[t])})" for t in tools], color=TEXT, fontsize=10, family="monospace")
    ax.invert_yaxis()
    ax.set_xlim(0, 2450)
    ax.set_xlabel("Latency (ms, 1 US-East client, network included)", color=TEXT, fontsize=11)
    ax.tick_params(axis="x", colors=MUTED, labelsize=10)
    ax.grid(axis="x", color=BORDER, linestyle="--", alpha=0.5)
    for spine in ax.spines.values():
        spine.set_color(BORDER)
    ax.legend(loc="lower right", frameon=True, facecolor=BG, edgecolor=BORDER, labelcolor=TEXT, fontsize=10)

    # Top-right card: Live Cloud Parity & Usage
    _card(bg_ax, 0.62, 0.45, 0.33, 0.29, edge=GREEN)
    bg_ax.text(0.64, 0.695, "Live Meko Cloud (cloud-v2)", color=GREEN, fontsize=17, fontweight="bold")
    totals = usage_json["totals"]
    cloud_lines = [
        f"Kill-Check 3: PASS ({parity_report['disagreements']}/{parity_report['compared_decisions']} = {parity_report['disagreement_rate']*100:.2f}%)",
        "  All 7 diffs: local BLOCK vs Cloud STEP_UP",
        "  Zero ALLOW flips | Zero catch/miss changes",
        f"Calls: {len(timings_raw)} live calls | 119 s wall",
        f"Usage: {totals['memory_search']}/1000 searches | {totals['memory_add']}/10000 adds",
        f"Datapacks: {totals['datapack_create']}/10 Free (6/6 hard cap locked)",
    ]
    for i, line in enumerate(cloud_lines):
        bg_ax.text(0.64, 0.645 - i * 0.035, line, color=TEXT, fontsize=11.5, family="monospace")

    # Bottom-right card: Real Meko Cloud AMP Postgres
    _card(bg_ax, 0.62, 0.14, 0.33, 0.27, edge=PURPLE)
    bg_ax.text(0.64, 0.365, "Real Meko AMP Postgres (Windows)", color=PURPLE, fontsize=17, fontweight="bold")
    amp_lines = [
        "Scope: SQL entity-store half of Arm D",
        "Engine: PostgreSQL 18.2 (TLS sslmode=require)",
        "Seeds: 30 sealed worlds (101..130)",
        "Queries: 4,249 | Wall: 541 s | Tables dropped",
        "Insert: 119.7 ms median / 167.3 ms p90",
        "Select: 112.4 ms median / 160.1 ms p90",
        "SQLite parity mismatches: 0",
    ]
    for i, line in enumerate(amp_lines):
        bg_ax.text(0.64, 0.320 - i * 0.028, line, color=TEXT, fontsize=11.5, family="monospace")

    _footer(bg_ax, "results/cloud/{cloud_parity_report,meko_usage,live_call_timings}.json, Windows AMP run")
    out = out_dir / "06_cloud_and_amp.png"
    fig.savefig(out, dpi=DPI, facecolor=BG)
    plt.close(fig)
    return out


def main() -> None:
    parser = argparse.ArgumentParser(description="Render 1920x1080 demo video visuals from committed results")
    parser.add_argument("--results-dir", type=Path, default=Path("results"))
    parser.add_argument("--out-dir", type=Path, default=Path("results/demo_assets"))
    args = parser.parse_args()

    args.out_dir.mkdir(parents=True, exist_ok=True)
    f6_json = json.loads((args.results_dir / "sealed_miss_sensitivity.json").read_text(encoding="utf-8"))
    g4_json = json.loads((args.results_dir / "quiet_reuse_weight_sensitivity.json").read_text(encoding="utf-8"))
    parity_report = json.loads((args.results_dir / "cloud" / "cloud_parity_report.json").read_text(encoding="utf-8"))
    usage_json = json.loads((args.results_dir / "cloud" / "meko_usage.json").read_text(encoding="utf-8"))
    timings_raw = json.loads((args.results_dir / "cloud" / "live_call_timings.json").read_text(encoding="utf-8"))

    generated: list[Path] = []
    generated.append(render_01_problem(args.out_dir))
    generated.append(render_02_four_arms(args.out_dir))
    p3_png, p3_mp4 = render_03_rotated_replay(args.out_dir)
    generated.append(p3_png)
    if p3_mp4 is not None:
        generated.append(p3_mp4)
    generated.append(render_04_sealed_headline(args.out_dir, f6_json))
    generated.append(render_05_honest_limits(args.out_dir, g4_json))
    generated.append(render_06_cloud_and_amp(args.out_dir, parity_report, usage_json, timings_raw))

    for p in generated:
        print(f"Rendered: {p} ({p.stat().st_size} bytes)")


if __name__ == "__main__":
    main()
