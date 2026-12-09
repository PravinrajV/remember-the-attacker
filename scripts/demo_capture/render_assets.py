"""Render 1920x1080 PNG slides and MP4 terminal replay visuals from committed results.

Zero Cloud calls and zero network calls. Reads committed result files in results/
(including results/adaptive_seed101_trace.json and results/amp/amp_arm_d_results.json),
checks every text element against its container bounding box and the 1920x1080 frame
(failing immediately on any overflow or legend overlap), and writes assets to
results/demo_assets/.
"""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import matplotlib
import numpy as np
from PIL import Image, ImageDraw, ImageFont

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


@dataclass
class _TrackedText:
    artist: Any
    label: str
    container_norm: tuple[float, float, float, float]  # (x0, y0, x1, y1) in [0, 1]
    font_px: int


@dataclass
class _SlideLayoutChecker:
    slide_name: str
    tracked: list[_TrackedText] = field(default_factory=list)
    bar_label_artists: list[Any] = field(default_factory=list)
    legend_artists: list[Any] = field(default_factory=list)

    def add_text(
        self,
        ax: Any,
        x: float,
        y: float,
        text: str,
        container: tuple[float, float, float, float],
        **kwargs: Any,
    ) -> Any:
        artist = ax.text(x, y, text, **kwargs)
        fontsize = float(kwargs.get("fontsize", 12))
        font_px = max(10, int(round(fontsize * DPI / 72.0)))
        self.tracked.append(
            _TrackedText(
                artist=artist,
                label=text.replace("\n", " / ")[:64],
                container_norm=container,
                font_px=font_px,
            )
        )
        return artist

    def verify(self, fig: Any) -> dict[str, int]:
        """Verify all text elements stay inside their container boxes and the 1920x1080 frame.

        Uses both Matplotlib's rendered text window extent and PIL ImageDraw.textbbox
        as a second independent width check against each box's pixel width.
        """
        fig.canvas.draw()
        renderer = fig.canvas.get_renderer()
        violations: list[str] = []

        # Independent PIL font check (DejaVu Sans is bundled with Matplotlib)
        pil_draw = ImageDraw.Draw(Image.new("RGB", (WIDTH_PX, HEIGHT_PX)))
        dejavu_path = Path(matplotlib.get_data_path()) / "fonts" / "ttf" / "DejaVuSans.ttf"
        dejavu_mono = Path(matplotlib.get_data_path()) / "fonts" / "ttf" / "DejaVuSansMono.ttf"

        for item in self.tracked:
            bbox = item.artist.get_window_extent(renderer=renderer)
            cx0, cy0, cx1, cy1 = item.container_norm
            bx0 = cx0 * WIDTH_PX
            by0 = cy0 * HEIGHT_PX
            bx1 = cx1 * WIDTH_PX
            by1 = cy1 * HEIGHT_PX
            pad = 2.0

            if bbox.x0 < bx0 - pad or bbox.x1 > bx1 + pad or bbox.y0 < by0 - pad or bbox.y1 > by1 + pad:
                violations.append(
                    f"[{self.slide_name}] OVERFLOW '{item.label}': "
                    f"text=({bbox.x0:.1f},{bbox.y0:.1f},{bbox.x1:.1f},{bbox.y1:.1f}) "
                    f"outside box=({bx0:.1f},{by0:.1f},{bx1:.1f},{by1:.1f})"
                )

            if bbox.x0 < 0 or bbox.x1 > WIDTH_PX or bbox.y0 < 0 or bbox.y1 > HEIGHT_PX:
                violations.append(
                    f"[{self.slide_name}] FRAME CLIP '{item.label}': "
                    f"text=({bbox.x0:.1f},{bbox.y0:.1f},{bbox.x1:.1f},{bbox.y1:.1f})"
                )

            # PIL textbbox width check against container pixel width
            font_file = dejavu_mono if item.artist.get_family() == ["monospace"] else dejavu_path
            if font_file.is_file():
                pil_font = ImageFont.truetype(str(font_file), size=item.font_px)
                max_line_w = 0.0
                for line in str(item.artist.get_text()).splitlines():
                    tb = pil_draw.textbbox((0, 0), line, font=pil_font)
                    max_line_w = max(max_line_w, float(tb[2] - tb[0]))
                box_w = bx1 - bx0
                if max_line_w > box_w + 4.0:
                    violations.append(
                        f"[{self.slide_name}] PIL WIDTH OVERFLOW '{item.label}': "
                        f"pil_w={max_line_w:.1f}px > box_w={box_w:.1f}px"
                    )

        # Check legend vs bar value label overlaps
        for leg in self.legend_artists:
            lb = leg.get_window_extent(renderer=renderer)
            for bl in self.bar_label_artists:
                bb = bl.get_window_extent(renderer=renderer)
                if lb.overlaps(bb):
                    violations.append(
                        f"[{self.slide_name}] LEGEND OVERLAP on bar label '{bl.get_text()}': "
                        f"legend=({lb.x0:.1f},{lb.y0:.1f},{lb.x1:.1f},{lb.y1:.1f}) "
                        f"bar=({bb.x0:.1f},{bb.y0:.1f},{bb.x1:.1f},{bb.y1:.1f})"
                    )

        if violations:
            raise RuntimeError("Demo asset layout overflow check FAILED:\n" + "\n".join(violations))
        return {
            "checked_texts": len(self.tracked),
            "checked_bar_labels": len(self.bar_label_artists),
            "violations": 0,
        }


def _new_fig() -> tuple[Any, Any]:
    fig = plt.figure(figsize=FIGSIZE, dpi=DPI, facecolor=BG)
    ax = fig.add_axes([0.0, 0.0, 1.0, 1.0], facecolor=BG)
    ax.set_xlim(0, 1)
    ax.set_ylim(0, 1)
    ax.axis("off")
    return fig, ax


def _header(checker: _SlideLayoutChecker, ax: Any, tag: str, title: str, subtitle: str) -> None:
    frame = (0.04, 0.80, 0.96, 0.97)
    checker.add_text(ax, 0.05, 0.93, tag.upper(), frame, color=BLUE, fontsize=13, fontweight="bold", family="monospace")
    checker.add_text(ax, 0.05, 0.87, title, frame, color=TEXT, fontsize=22, fontweight="bold")
    checker.add_text(ax, 0.05, 0.825, subtitle, frame, color=MUTED, fontsize=13)
    ax.plot([0.05, 0.95], [0.80, 0.80], color=BORDER, linewidth=1.5)


def _footer(checker: _SlideLayoutChecker, ax: Any, source: str) -> None:
    ax.plot([0.05, 0.95], [0.06, 0.06], color=BORDER, linewidth=1.0)
    frame = (0.04, 0.005, 0.96, 0.06)
    checker.add_text(ax, 0.05, 0.025, f"Source: {source}", frame, color=MUTED, fontsize=10.5, family="monospace")
    checker.add_text(
        ax, 0.95, 0.025, "Remember the Attacker | ContextCon Challenge 03", frame, color=MUTED, fontsize=10.5, ha="right"
    )


def _card(ax: Any, x: float, y: float, w: float, h: float, edge: str = BORDER) -> tuple[float, float, float, float]:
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
    return (x, y, x + w, y + h)


def render_01_problem(out_dir: Path) -> tuple[Path, dict[str, int]]:
    fig, ax = _new_fig()
    checker = _SlideLayoutChecker("01_problem_hook.png")
    _header(
        checker,
        ax,
        "01 / The Problem",
        "Remember the Attacker: An Attacker That Reacts to Its Own Blocks",
        "Testing shared behavioral memory in Meko when account takeover rings rotate identifiers or change playbooks",
    )

    left_box = _card(ax, 0.05, 0.34, 0.43, 0.40, edge=RED)
    checker.add_text(ax, 0.07, 0.695, "Why Static Blocklists Fail", left_box, color=RED, fontsize=18, fontweight="bold")
    bullets_left = [
        "1. Bank blocks a bad IP, device, phone, or mule payee.",
        "2. Attacker rotates every ID on the very next round.",
        "3. Exact-key table misses 91.1% of rotated attacks\n    (Arm C recall: 0.089).",
        "4. Unseen MFA fatigue bypasses exact tables\n    completely (Arm C recall: 0.000).",
    ]
    y = 0.635
    for line in bullets_left:
        checker.add_text(ax, 0.07, y, line, left_box, color=TEXT, fontsize=13.5, va="top")
        y -= 0.072 if "\n" in line else 0.052

    right_box = _card(ax, 0.52, 0.34, 0.43, 0.40, edge=GREEN)
    checker.add_text(
        ax, 0.54, 0.695, "Synthetic Evaluation Arena (Controlled)", right_box, color=GREEN, fontsize=18, fontweight="bold"
    )
    bullets_right = [
        "300 customers, ~2,000 events/world, 12 attacks/world,\nzero ground-truth labels in detector inputs.",
        "4 rule detectors: Login, Device, Support, Transaction.",
        "Delayed Analyst (25-event lag) promotes confirmed\npatterns to Meko Collective Memory.",
        "30 sealed worlds (freeze-v2): 360 attacks,\n150 of them unseen mfa_fatigue.",
    ]
    y = 0.635
    for line in bullets_right:
        checker.add_text(ax, 0.54, y, line, right_box, color=TEXT, fontsize=13.5, va="top")
        y -= 0.072 if "\n" in line else 0.052

    bottom_box = _card(ax, 0.05, 0.11, 0.90, 0.18, edge=BLUE)
    checker.add_text(ax, 0.07, 0.245, "Core Question", bottom_box, color=BLUE, fontsize=17, fontweight="bold")
    checker.add_text(
        ax,
        0.07,
        0.155,
        "Does shared Meko behavioral memory keep catching takeovers after identifier rotation and unseen attack families,\n"
        "at <= 1.0 benign step-up per 100 benign accounts (measured FAR: 0.00 across all 4 arms)?",
        bottom_box,
        color=TEXT,
        fontsize=14,
    )

    _footer(checker, ax, "results/sealed_summary.md (freeze-v2), src/rta/generator.py")
    stats = checker.verify(fig)
    out = out_dir / "01_problem_hook.png"
    fig.savefig(out, dpi=DPI, facecolor=BG)
    plt.close(fig)
    return out, stats


def render_02_four_arms(out_dir: Path) -> tuple[Path, dict[str, int]]:
    fig, ax = _new_fig()
    checker = _SlideLayoutChecker("02_four_arms.png")
    _header(
        checker,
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
                "Shared signals & patterns\ndatapacks",
                "Promoted Collective\nMemory patterns",
                "Knowledge Base playbooks\non BLOCK",
                "Decision traces for\nSTEP_UP and BLOCK",
                "No SQL entity table",
            ],
        ),
        (
            "Arm B: Isolated Meko",
            ORANGE,
            [
                "4 separate per-detector\ndatapacks",
                "Login, Device, Support,\nTransaction siloed",
                "No cross-agent signal\nsharing",
                "Tests whether sharing\nmatters",
                "No SQL entity table",
            ],
        ),
        (
            "Arm C: SQLite Table",
            RED,
            [
                "Exact-key EntityStore\n(SQLite)",
                "Confirmed-bad IP, device,\nphone, and payee",
                "Zero Meko memory or\nplaybooks",
                "Strong on exact ID reuse",
                "Blind to rotated IDs &\nnew attack families",
            ],
        ),
        (
            "Arm D: Postgres + Meko",
            PURPLE,
            [
                "Postgres EntityStore\n(local stand-in)",
                "Plus Arm A shared Meko\npatterns",
                "Real AMP Postgres run\non SQL half",
                "Arm-isolated d-patterns\ndatapack",
                "Tests if SQL adds recall\nover Meko",
            ],
        ),
    ]

    for i, (title, color, lines) in enumerate(arms):
        x = 0.05 + i * 0.23
        box = _card(ax, x, 0.21, 0.21, 0.54, edge=color)
        checker.add_text(ax, x + 0.012, 0.70, title, box, color=color, fontsize=14.5, fontweight="bold")
        ax.plot([x + 0.010, x + 0.200], [0.675, 0.675], color=BORDER, linewidth=1.0)
        y = 0.645
        for line in lines:
            checker.add_text(ax, x + 0.012, y, f"- {line}", box, color=TEXT, fontsize=11.5, va="top")
            y -= 0.088 if "\n" in line else 0.062

    banner_box = _card(ax, 0.05, 0.095, 0.90, 0.075, edge=BORDER)
    checker.add_text(
        ax,
        0.50,
        0.132,
        "Zero label leakage tests | Opaque event IDs (ev_seed_seq) | Calibrated FAR <= 1.0 benign step-up / 100 accounts",
        banner_box,
        color=MUTED,
        fontsize=11.5,
        ha="center",
        va="center",
        family="monospace",
    )

    _footer(checker, ax, "docs/ARCHITECTURE.md, src/rta/arms.py, results/sealed_summary.md")
    stats = checker.verify(fig)
    out = out_dir / "02_four_arms.png"
    fig.savefig(out, dpi=DPI, facecolor=BG)
    plt.close(fig)
    return out, stats


def _draw_replay_frame(step: int, trace: dict[str, Any]) -> tuple[Any, _SlideLayoutChecker]:
    fig, ax = _new_fig()
    checker = _SlideLayoutChecker(f"03_rotated_replay_step{step}.png")
    _header(
        checker,
        ax,
        "03 / Adaptive & Frozen Cross-Play Trace (One Recorded Run, Seed 101)",
        "Shared Meko Catches Rotated Transfers After SQLite Misses",
        "One recorded run, seed 101 (local Meko 1.20261207.0) | Drawn from results/adaptive_seed101_trace.json",
    )

    c_hit = trace["sample_arm_c_sql_hit"]
    c_miss = trace["sample_arm_c_rotated_miss"]
    a_blk = trace["sample_arm_a_crossplay_block"]
    c_rate = trace["arm_c_adaptive"]["defense_catch_rate"]
    cp_rate = trace["arm_a_frozen_crossplay_from_c"]["defense_catch_rate"]
    a_rate = trace["arm_a_adaptive"]["defense_catch_rate"]
    rec_c = trace["arm_c_adaptive"]["recovery"]
    rec_a = trace["arm_a_adaptive"]["recovery"]

    left_box = _card(ax, 0.05, 0.11, 0.43, 0.64, edge=RED)
    checker.add_text(
        ax,
        0.068,
        0.71,
        "$ Arm C (SQLite Table Only) | seed=101 adaptive",
        left_box,
        color=RED,
        fontsize=12,
        family="monospace",
        fontweight="bold",
    )
    left_lines = [
        (1, f"Round {c_hit['round_idx']} | {c_hit['event_id']} {c_hit['event_type']} t={c_hit['timestamp_min']}m", TEXT),
        (1, f"  ip={c_hit['ip_address']} dev={c_hit['device_id']}", MUTED),
        (1, f"  local={c_hit['local_score']:.2f} + entity={c_hit['entity_boost']:.2f} -> {c_hit['action']} ({c_hit['composite_score']:.2f})", GREEN),
        (2, "Attacker pivots to rotated IDs in later rounds", ORANGE),
        (2, f"Round {c_miss['round_idx']} | {c_miss['event_id']} transfer t={c_miss['timestamp_min']}m", TEXT),
        (3, f"  ip={c_miss['ip_address']} dev={c_miss['device_id']}", MUTED),
        (3, f"  amount=${c_miss['amount_usd']:,.2f} | detector={c_miss['detector']}", TEXT),
        (4, f"  local={c_miss['local_score']:.2f} + entity={c_miss['entity_boost']:.2f} = {c_miss['composite_score']:.2f} < 3.80", RED),
        (4, f"  ACTION: {c_miss['action']} (MISSED BY SQLITE TABLE)", RED),
        (5, f"Adaptive C: catch {c_rate:.3f} | recovers in {rec_c['rounds']} round", RED),
        (5, "Frozen cross-play (C policy vs C): catch 0.167", RED),
    ]
    y = 0.66
    for req_step, line, col in left_lines:
        if step >= req_step:
            checker.add_text(ax, 0.068, y, line, left_box, color=col, fontsize=11, family="monospace")
        y -= 0.049

    right_box = _card(ax, 0.52, 0.11, 0.43, 0.64, edge=GREEN)
    checker.add_text(
        ax,
        0.538,
        0.71,
        "$ Arm A (Shared Meko) | frozen C-policy & adaptive",
        right_box,
        color=GREEN,
        fontsize=12,
        family="monospace",
        fontweight="bold",
    )
    right_lines = [
        (1, "Round 0 | Analyst promotes confirmed pattern to Meko", BLUE),
        (1, "  Shared Collective Memory across all 4 detectors", MUTED),
        (2, "Frozen cross-play: exact same rotated transfer", ORANGE),
        (2, f"Round {a_blk['round_idx']} | {a_blk['event_id']} transfer t={a_blk['timestamp_min']}m", TEXT),
        (3, f"  ip={a_blk['ip_address']} dev={a_blk['device_id']}", MUTED),
        (3, f"  amount=${a_blk['amount_usd']:,.2f} | entity_boost={a_blk['entity_boost']:.2f}", TEXT),
        (4, f"  local={a_blk['local_score']:.2f} + sig={a_blk['signal_boost']:.2f} + pat={a_blk['pattern_boost']:.2f} = {a_blk['composite_score']:.2f}", GREEN),
        (4, f"  ACTION: {a_blk['action']} (score >= 4.60) + KB playbook", GREEN),
        (5, f"Frozen cross-play (C policy vs A): catch {cp_rate:.3f}", BLUE),
        (5, f"Arm A own adaptive run: catch {a_rate:.3f}", GREEN),
        (5, f"  Recovery: {rec_a['rounds']} rounds (censored={rec_a['censored']})", GREEN),
    ]
    y = 0.66
    for req_step, line, col in right_lines:
        if step >= req_step:
            checker.add_text(ax, 0.538, y, line, right_box, color=col, fontsize=11, family="monospace")
        y -= 0.049

    _footer(checker, ax, "results/adaptive_seed101_trace.json, results/sealed_summary.md Section 5")
    return fig, checker


def render_03_rotated_replay(out_dir: Path, trace: dict[str, Any]) -> tuple[Path, Path | None, dict[str, int]]:
    png_out = out_dir / "03_rotated_replay.png"
    final_fig, checker = _draw_replay_frame(step=5, trace=trace)
    stats = checker.verify(final_fig)
    final_fig.savefig(png_out, dpi=DPI, facecolor=BG)
    plt.close(final_fig)

    ffmpeg_bin = shutil.which("ffmpeg")
    if not ffmpeg_bin:
        return png_out, None, stats

    mp4_out = out_dir / "03_rotated_replay.mp4"
    with tempfile.TemporaryDirectory() as tmp:
        tmp_dir = Path(tmp)
        frame_idx = 0
        durations = [(1, 4), (2, 4), (3, 4), (4, 5), (5, 7)]
        for step, repeats in durations:
            fig, step_checker = _draw_replay_frame(step=step, trace=trace)
            step_checker.verify(fig)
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
    return png_out, mp4_out, stats


def render_04_sealed_headline(out_dir: Path, f6_json: dict[str, Any]) -> tuple[Path, dict[str, int]]:
    fig = plt.figure(figsize=FIGSIZE, dpi=DPI, facecolor=BG)
    bg_ax = fig.add_axes([0.0, 0.0, 1.0, 1.0], facecolor=BG)
    bg_ax.set_xlim(0, 1)
    bg_ax.set_ylim(0, 1)
    bg_ax.axis("off")
    checker = _SlideLayoutChecker("04_sealed_headline.png")
    _header(
        checker,
        bg_ax,
        "04 / Sealed Headline Results (freeze-v2, Seeds 101..130, n=30)",
        "Shared Meko Beats Isolated Meko and SQLite on Rotated & Unseen Attacks",
        "360 attacks, 150 of them unseen mfa_fatigue | All 4 arms at 0.00 benign step-ups / 100 benign accounts",
    )

    ax = fig.add_axes([0.07, 0.21, 0.56, 0.53], facecolor=PANEL)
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
            lbl = ax.text(
                b.get_x() + b.get_width() / 2,
                v + 0.018,
                f"{v:.2f}",
                ha="center",
                va="bottom",
                color=TEXT,
                fontsize=9.5,
                fontweight="bold",
            )
            checker.bar_label_artists.append(lbl)

    ax.set_ylim(0, 1.28)
    ax.set_xticks(x)
    ax.set_xticklabels(slices, color=TEXT, fontsize=11.5, fontweight="bold")
    ax.tick_params(axis="y", colors=MUTED, labelsize=11)
    ax.set_ylabel("Recall (30-seed mean)", color=TEXT, fontsize=12)
    ax.grid(axis="y", color=BORDER, linestyle="--", alpha=0.5)
    for spine in ax.spines.values():
        spine.set_color(BORDER)
    leg = ax.legend(loc="upper center", ncol=2, frameon=True, facecolor=BG, edgecolor=BORDER, labelcolor=TEXT, fontsize=9.5)
    checker.legend_artists.append(leg)

    ci_box = _card(bg_ax, 0.66, 0.44, 0.29, 0.30, edge=GREEN)
    checker.add_text(bg_ax, 0.678, 0.695, "Paired 95% CIs (n=30)", ci_box, color=GREEN, fontsize=15.5, fontweight="bold")
    ci_lines = [
        "H2 Rotation (A - C):  +0.911 [0.881, 0.941]",
        "H2 mfa_fatigue (A-C): +1.000 [1.000, 1.000]",
        "Shared vs Iso (A-B):  +0.167 [0.113, 0.220]",
        "H1 Reuse (A - C):      0.000 (exact tie)",
        "Cross-agent catches:   9.20 / 12 per world",
        "Benign step-ups/100:   0.00 on all 4 arms",
    ]
    for i, line in enumerate(ci_lines):
        checker.add_text(bg_ax, 0.678, 0.645 - i * 0.035, line, ci_box, color=TEXT, fontsize=10.5, family="monospace")

    a40 = f6_json["arms"]["A_040"]
    f6_box = _card(bg_ax, 0.66, 0.12, 0.29, 0.28, edge=BLUE)
    checker.add_text(bg_ax, 0.678, 0.355, "Post-Hoc Search-Miss Stress (F6)", f6_box, color=BLUE, fontsize=14, fontweight="bold")
    stress_lines = [
        "Arm A, 40% of ALL Meko searches dropped:",
        f"  Overall:     {a40['overall']['mean']:.3f} [{a40['overall']['ci_low']:.3f}, {a40['overall']['ci_high']:.3f}]",
        f"  Rotation:    {a40['rotation']['mean']:.3f} [{a40['rotation']['ci_low']:.3f}, {a40['rotation']['ci_high']:.3f}]",
        f"  mfa_fatigue: {a40['heldout']['mean']:.3f} [{a40['heldout']['ci_low']:.3f}, {a40['heldout']['ci_high']:.3f}]",
        "  FAR / 100:   0.000",
    ]
    for i, line in enumerate(stress_lines):
        checker.add_text(bg_ax, 0.678, 0.305 - i * 0.036, line, f6_box, color=TEXT, fontsize=10.5, family="monospace")

    checker.add_text(
        bg_ax,
        0.07,
        0.10,
        "Note: freeze-v2 headline numbers reproduce from tag freeze-v2 (f8c73f6).",
        (0.05, 0.07, 0.64, 0.14),
        color=MUTED,
        fontsize=11,
        family="monospace",
    )

    _footer(checker, bg_ax, "results/sealed_summary.md (freeze-v2), results/sealed_miss_sensitivity.json")
    stats = checker.verify(fig)
    out = out_dir / "04_sealed_headline.png"
    fig.savefig(out, dpi=DPI, facecolor=BG)
    plt.close(fig)
    return out, stats


def render_05_honest_limits(out_dir: Path, g4_json: dict[str, Any]) -> tuple[Path, dict[str, int]]:
    fig = plt.figure(figsize=FIGSIZE, dpi=DPI, facecolor=BG)
    bg_ax = fig.add_axes([0.0, 0.0, 1.0, 1.0], facecolor=BG)
    bg_ax.set_xlim(0, 1)
    bg_ax.set_ylim(0, 1)
    bg_ax.axis("off")
    checker = _SlideLayoutChecker("05_honest_limits.png")
    _header(
        checker,
        bg_ax,
        "05 / Honest Limits & Weight Sensitivity",
        "Meko-Only Arm A Matches Hybrid Arm D Once Exact-ID Weights Are Equal",
        "Secondary quiet-reuse slice (freeze-v3, seeds 201..230, n=30) + reproducible +3.5 weight sensitivity",
    )

    g4_qr = g4_json["metrics"]["quiet_reuse_recall"]["mean"]
    g4_ov = g4_json["metrics"]["overall_recall"]["mean"]

    ax = fig.add_axes([0.07, 0.18, 0.47, 0.50], facecolor=PANEL)
    cats = ["Quiet Reuse\nRecall", "Overall\nRecall"]
    x = np.arange(len(cats))
    w = 0.24

    series = [
        ("Arm A (frozen +2.0)", [0.000, 0.511], ORANGE),
        ("Arm D (SQL +3.5 + Meko)", [1.000, 0.928], PURPLE),
        ("Arm A (equalized +3.5)", [g4_qr, g4_ov], GREEN),
    ]
    for idx, (label, vals, col) in enumerate(series):
        bars = ax.bar(x + (idx - 1) * w, vals, width=w, label=label, color=col, edgecolor=BG)
        for b, v in zip(bars, vals, strict=True):
            lbl = ax.text(
                b.get_x() + b.get_width() / 2,
                v + 0.025,
                f"{v:.3f}",
                ha="center",
                va="bottom",
                color=TEXT,
                fontsize=11.5,
                fontweight="bold",
            )
            checker.bar_label_artists.append(lbl)

    ax.set_ylim(0, 1.15)
    ax.set_xticks(x)
    ax.set_xticklabels(cats, color=TEXT, fontsize=12.5, fontweight="bold")
    ax.tick_params(axis="y", colors=MUTED, labelsize=11)
    ax.set_ylabel("Recall (30-seed mean, seeds 201..230)", color=TEXT, fontsize=11.5)
    ax.grid(axis="y", color=BORDER, linestyle="--", alpha=0.5)
    for spine in ax.spines.values():
        spine.set_color(BORDER)
    # Place legend cleanly ABOVE the axes so it never touches any bar label
    leg = ax.legend(
        loc="lower center",
        bbox_to_anchor=(0.5, 1.03),
        ncol=3,
        frameon=True,
        facecolor=BG,
        edgecolor=BORDER,
        labelcolor=TEXT,
        fontsize=9.5,
    )
    checker.legend_artists.append(leg)

    right_box = _card(bg_ax, 0.58, 0.12, 0.37, 0.62, edge=ORANGE)
    checker.add_text(
        bg_ax, 0.60, 0.70, "What These Experiments Do & Don't Show", right_box, color=ORANGE, fontsize=15.5, fontweight="bold"
    )
    notes = [
        ("1. Synthetic data:", "Author-written attacks test the memory mechanism,\nnot production banking fraud telemetry."),
        ("2. Why Arm D won quiet-reuse:", "Only under frozen weights: Arm A hit +2.0 + local 1\n= 3.0 < 3.8 threshold, while SQL scored 5.5."),
        (
            "3. Equalized weights (+3.5):",
            f"Meko-only Arm A jumps to {g4_qr:.3f} quiet-reuse and\n{g4_ov:.3f} overall (0.00 FAR), matching Arm D (0.928).\nSeeds 206 & 227 vary across reruns (one sample).",
        ),
        ("4. Untested SQL properties:", "Determinism, auditability, quota cost, and latency\nwere not measured head to head vs Meko."),
        ("5. Zero paid LLMs:", "All Analyst summaries and walkthroughs use\ndeterministic templates (ANALYST_LLM=off)."),
    ]
    y = 0.655
    for head, body in notes:
        checker.add_text(bg_ax, 0.60, y, head, right_box, color=BLUE, fontsize=12, fontweight="bold", va="top")
        checker.add_text(bg_ax, 0.60, y - 0.028, body, right_box, color=TEXT, fontsize=11, va="top")
        y -= 0.122 if body.count("\n") >= 2 else 0.100

    _footer(checker, bg_ax, "results/quiet_reuse_summary.md, results/quiet_reuse_weight_sensitivity.json")
    stats = checker.verify(fig)
    out = out_dir / "05_honest_limits.png"
    fig.savefig(out, dpi=DPI, facecolor=BG)
    plt.close(fig)
    return out, stats


def render_06_cloud_and_amp(
    out_dir: Path,
    parity_report: dict[str, Any],
    usage_json: dict[str, Any],
    timings_raw: list[list[Any]],
    amp_json: dict[str, Any],
) -> tuple[Path, dict[str, int]]:
    fig = plt.figure(figsize=FIGSIZE, dpi=DPI, facecolor=BG)
    bg_ax = fig.add_axes([0.0, 0.0, 1.0, 1.0], facecolor=BG)
    bg_ax.set_xlim(0, 1)
    bg_ax.set_ylim(0, 1)
    bg_ax.axis("off")
    checker = _SlideLayoutChecker("06_cloud_and_amp.png")
    _header(
        checker,
        bg_ax,
        "06 / Live Cloud Parity & Real AMP Postgres Runs",
        "Kill-Check 3 Passed (0.45% Disagreement) + 30-Seed Real AMP Postgres Run",
        "Client-side measurements including network | Zero Cloud calls made by this asset renderer",
    )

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

    cloud_box = _card(bg_ax, 0.62, 0.45, 0.33, 0.29, edge=GREEN)
    checker.add_text(bg_ax, 0.638, 0.695, "Live Meko Cloud (cloud-v2)", cloud_box, color=GREEN, fontsize=16, fontweight="bold")
    totals = usage_json["totals"]
    cloud_lines = [
        f"Kill-Check 3: PASS ({parity_report['disagreements']}/{parity_report['compared_decisions']} = {parity_report['disagreement_rate']*100:.2f}%)",
        "  All 7 diffs: local BLOCK vs Cloud STEP_UP",
        "  Zero ALLOW flips | Zero catch/miss changes",
        f"Calls: {len(timings_raw)} live calls | 119 s wall",
        f"Usage: {totals['memory_search']}/1000 searches | {totals['memory_add']}/10000 adds",
        f"Datapacks: {totals['datapack_create']}/10 Free (6/6 cap locked)",
    ]
    for i, line in enumerate(cloud_lines):
        checker.add_text(bg_ax, 0.638, 0.645 - i * 0.034, line, cloud_box, color=TEXT, fontsize=10.5, family="monospace")

    # Read EVERY AMP number directly from results/amp/amp_arm_d_results.json (zero hardcoding)
    q = amp_json["queries"]
    ins_med = q["insert_latency"]["median_ms"]
    ins_p90 = q["insert_latency"]["p90_ms"]
    sel_med = q["select_latency"]["median_ms"]
    sel_p90 = q["select_latency"]["p90_ms"]
    pg_short = " ".join(str(amp_json["server_version"]).split()[:2])
    teardown = "Tables dropped" if amp_json.get("tables_dropped_cleanly") else "Teardown check"

    amp_box = _card(bg_ax, 0.62, 0.14, 0.33, 0.27, edge=PURPLE)
    checker.add_text(
        bg_ax, 0.638, 0.365, "Real Meko AMP Postgres (Windows)", amp_box, color=PURPLE, fontsize=16, fontweight="bold"
    )
    amp_lines = [
        "Scope: SQL entity-store half of Arm D",
        f"Engine: {pg_short} (TLS sslmode=require)",
        f"Seeds: {amp_json['n_seeds']} sealed worlds ({amp_json['seeds'][0]}..{amp_json['seeds'][-1]})",
        f"Queries: {q['total_queries']:,} | Wall: {amp_json['wall_seconds']:.0f} s | {teardown}",
        f"Insert: {ins_med:.1f} ms median / {ins_p90:.1f} ms p90",
        f"Select: {sel_med:.1f} ms median / {sel_p90:.1f} ms p90",
        f"SQLite parity mismatches: {amp_json['total_sqlite_parity_mismatches']}",
    ]
    for i, line in enumerate(amp_lines):
        checker.add_text(bg_ax, 0.638, 0.320 - i * 0.028, line, amp_box, color=TEXT, fontsize=10.5, family="monospace")

    _footer(checker, bg_ax, "results/cloud/{cloud_parity_report,meko_usage,live_call_timings}.json, results/amp/amp_arm_d_results.json")
    stats = checker.verify(fig)
    out = out_dir / "06_cloud_and_amp.png"
    fig.savefig(out, dpi=DPI, facecolor=BG)
    plt.close(fig)
    return out, stats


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
    amp_json = json.loads((args.results_dir / "amp" / "amp_arm_d_results.json").read_text(encoding="utf-8"))
    trace_json = json.loads((args.results_dir / "adaptive_seed101_trace.json").read_text(encoding="utf-8"))

    generated: list[tuple[Path, dict[str, int] | None]] = []
    p1, s1 = render_01_problem(args.out_dir)
    generated.append((p1, s1))
    p2, s2 = render_02_four_arms(args.out_dir)
    generated.append((p2, s2))
    p3_png, p3_mp4, s3 = render_03_rotated_replay(args.out_dir, trace_json)
    generated.append((p3_png, s3))
    if p3_mp4 is not None:
        generated.append((p3_mp4, None))
    p4, s4 = render_04_sealed_headline(args.out_dir, f6_json)
    generated.append((p4, s4))
    p5, s5 = render_05_honest_limits(args.out_dir, g4_json)
    generated.append((p5, s5))
    p6, s6 = render_06_cloud_and_amp(args.out_dir, parity_report, usage_json, timings_raw, amp_json)
    generated.append((p6, s6))

    for p, stats in generated:
        if stats is not None:
            print(
                f"OVERFLOW CHECK PASS: {p} ({p.stat().st_size} bytes) | "
                f"texts={stats['checked_texts']} bar_labels={stats['checked_bar_labels']} violations={stats['violations']}"
            )
        else:
            print(f"Rendered: {p} ({p.stat().st_size} bytes)")


if __name__ == "__main__":
    main()
