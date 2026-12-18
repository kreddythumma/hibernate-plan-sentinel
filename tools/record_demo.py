"""Record a real-stdout terminal replay to docs/video/demo.mp4, demo.gif, and manifest.json.

Exists to prove every terminal line shown in the README demo was captured from
real CLI execution (never hand-typed), paced by measured wall time and encoded
via ffmpeg two-pass palette GIF.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Any

from PIL import Image, ImageDraw, ImageFont

REPO_ROOT = Path(__file__).resolve().parents[1]
VIDEO_DIR = REPO_ROOT / "docs" / "video"

COMMANDS: list[tuple[str, list[str]]] = [
    (
        "1. Compare N=5 unit fixture vs N=2,000 prod-like (composite indexed)",
        [
            sys.executable,
            "-m",
            "hibernate_plan_sentinel",
            "compare",
            "--unit-accounts",
            "5",
            "--prod-accounts",
            "2000",
        ],
    ),
    (
        "2. Compare unindexed cardinality cliff (6.9M rows scanned)",
        [
            sys.executable,
            "-m",
            "hibernate_plan_sentinel",
            "compare",
            "--unit-accounts",
            "5",
            "--prod-accounts",
            "2000",
            "--index-mode",
            "none",
            "--fail-on-violation",
        ],
    ),
    (
        "3. Audit composite-index leftmost-prefix violation on ledger_entries",
        [
            sys.executable,
            "-m",
            "hibernate_plan_sentinel",
            "audit-ddl",
            "--sql",
            "SELECT entry_id FROM ledger_entries "
            "WHERE status = 'POSTED' AND posted_at >= '2026-08-01'",
        ],
    ),
    (
        "4. Verify tiny lookup table suppression (currency_codes: 12 rows)",
        [
            sys.executable,
            "-m",
            "hibernate_plan_sentinel",
            "audit-query",
            "--accounts",
            "2000",
            "--sql",
            "SELECT currency_code, currency_name FROM currency_codes",
        ],
    ),
]


def _get_mono_font(size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    for path in (
        "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationMono-Regular.ttf",
    ):
        if Path(path).exists():
            return ImageFont.truetype(path, size=size)
    return ImageFont.load_default()


def _display_cmd(cmd: list[str]) -> str:
    pretty = ["python3" if c == sys.executable else c for c in cmd]
    out: list[str] = []
    for tok in pretty:
        if " " in tok:
            out.append(f'"{tok}"')
        else:
            out.append(tok)
    return "$ " + " ".join(out)


def _wrap_line(line: str, width: int = 92) -> list[str]:
    if len(line) <= width:
        return [line]
    chunks: list[str] = []
    while len(line) > width:
        chunks.append(line[:width])
        line = "  " + line[width:]
    if line:
        chunks.append(line)
    return chunks


def _render_frame(
    title: str,
    lines: list[tuple[str, str]],
    font: ImageFont.FreeTypeFont | ImageFont.ImageFont,
    title_font: ImageFont.FreeTypeFont | ImageFont.ImageFont,
) -> Image.Image:
    width, height = 980, 560
    img = Image.new("RGB", (width, height), "#0b1120")
    draw = ImageDraw.Draw(img)

    # Terminal window frame.
    draw.rounded_rectangle(
        [(14, 14), (width - 14, height - 14)],
        radius=12,
        fill="#0f172a",
        outline="#334155",
    )
    draw.rectangle([(15, 50), (width - 15, 51)], fill="#1e293b")
    for idx, color in enumerate(("#ef4444", "#f59e0b", "#22c55e")):
        cx = 36 + idx * 20
        draw.ellipse([(cx - 5, 27), (cx + 5, 37)], fill=color)

    draw.text((106, 24), f"hibernate-plan-sentinel  |  {title}", fill="#94a3b8", font=title_font)

    y = 66
    max_lines = 23
    visible = lines[-max_lines:]
    for color, text in visible:
        draw.text((28, y), text, fill=color, font=font)
        y += 20
    return img


def main() -> int:
    """Execute commands, capture real stdout, and encode demo.mp4 + demo.gif."""
    VIDEO_DIR.mkdir(parents=True, exist_ok=True)
    env = dict(os.environ)
    env["PYTHONPATH"] = str(REPO_ROOT / "src")

    # Warm Python import before measuring wall times.
    subprocess.run(
        [sys.executable, "-c", "import hibernate_plan_sentinel"],
        cwd=REPO_ROOT,
        env=env,
        capture_output=True,
        check=True,
    )

    manifest_entries: list[dict[str, Any]] = []
    captured_segments: list[tuple[str, str, list[str], int, float]] = []

    for label, cmd in COMMANDS:
        t0 = time.monotonic()
        proc = subprocess.run(
            cmd, cwd=REPO_ROOT, env=env, capture_output=True, text=True, check=False
        )
        wall = round(time.monotonic() - t0, 4)
        combined = proc.stdout.strip().splitlines()
        if proc.stderr.strip():
            combined.extend(proc.stderr.strip().splitlines())
        cmd_str = _display_cmd(cmd)
        manifest_entries.append(
            {
                "label": label,
                "command": cmd_str,
                "exit_code": proc.returncode,
                "wall_time_sec": wall,
                "stdout_lines": len(combined),
            }
        )
        captured_segments.append((label, cmd_str, combined, proc.returncode, wall))

    font = _get_mono_font(15)
    title_font = _get_mono_font(13)

    with tempfile.TemporaryDirectory() as tmp_dir:
        tmp = Path(tmp_dir)
        frame_idx = 0

        def _save_frames(
            title: str,
            buffer: list[tuple[str, str]],
            repeat: int,
        ) -> None:
            nonlocal frame_idx
            frame = _render_frame(title, buffer, font, title_font)
            for _ in range(repeat):
                frame.save(tmp / f"frame_{frame_idx:04d}.png")
                frame_idx += 1

        for label, cmd_str, out_lines, code, wall in captured_segments:
            buf: list[tuple[str, str]] = [("#38bdf8", f"# {label}")]
            for wrapped in _wrap_line(cmd_str):
                buf.append(("#f8fafc", wrapped))
            _save_frames(label, buf, repeat=6)

            for raw_line in out_lines:
                color = "#cbd5e1"
                if "FAIL" in raw_line or "VIOLATION" in raw_line:
                    color = "#f87171"
                elif "PASS" in raw_line or "[OK]" in raw_line:
                    color = "#34d399"
                elif "amplification" in raw_line:
                    color = "#fbbf24"
                for wrapped in _wrap_line(raw_line):
                    buf.append((color, wrapped))
                _save_frames(label, buf, repeat=2)

            exit_color = "#34d399" if code == 0 else "#f87171"
            buf.append((exit_color, f"[exit={code} | wall={wall:.3f}s]"))
            hold = max(16, min(32, int(wall * 10) + 18))
            _save_frames(label, buf, repeat=hold)

        mp4_path = VIDEO_DIR / "demo.mp4"
        gif_path = VIDEO_DIR / "demo.gif"
        palette_path = tmp / "palette.png"

        subprocess.run(
            [
                "ffmpeg",
                "-y",
                "-framerate",
                "10",
                "-i",
                str(tmp / "frame_%04d.png"),
                "-c:v",
                "libx264",
                "-pix_fmt",
                "yuv420p",
                "-movflags",
                "+faststart",
                str(mp4_path),
            ],
            capture_output=True,
            check=True,
        )
        subprocess.run(
            [
                "ffmpeg",
                "-y",
                "-i",
                str(mp4_path),
                "-vf",
                "fps=8,scale=840:-1:flags=lanczos,palettegen=stats_mode=diff",
                str(palette_path),
            ],
            capture_output=True,
            check=True,
        )
        subprocess.run(
            [
                "ffmpeg",
                "-y",
                "-i",
                str(mp4_path),
                "-i",
                str(palette_path),
                "-lavfi",
                "fps=8,scale=840:-1:flags=lanczos[x];[x][1:v]paletteuse=dither=bayer",
                str(gif_path),
            ],
            capture_output=True,
            check=True,
        )

    manifest = {
        "note": "Replay of real captured stdout paced by measured wall time.",
        "fps": 10,
        "segments": manifest_entries,
    }
    (VIDEO_DIR / "manifest.json").write_text(
        json.dumps(manifest, indent=2) + "\n", encoding="utf-8"
    )
    gif_kb = round((VIDEO_DIR / "demo.gif").stat().st_size / 1024.0, 1)
    mp4_kb = round((VIDEO_DIR / "demo.mp4").stat().st_size / 1024.0, 1)
    print(f"Recorded demo.mp4 ({mp4_kb} KB), demo.gif ({gif_kb} KB), and manifest.json")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
