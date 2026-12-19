#!/usr/bin/env python3
"""Frame or generate a minimalist European newspaper spot illustration (Option C) for the daily briefing."""
from __future__ import annotations

import argparse
import base64
import json
import os
import re
import shutil
import sys
from io import BytesIO
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from PIL import Image, ImageChops, ImageOps

MODELS = ("gemini-3.1-flash-image", "gemini-2.5-flash-image")
API_BASE = "https://generativelanguage.googleapis.com/v1beta/models"
ENV_FALLBACK_PATH = Path("/home/opc/.hermes/.env")
TARGET_SIZE = (1200, 900)  # 4:3

STYLE_TEMPLATE = """Create a minimalist editorial spot illustration for a German morning news briefing ("unminuto.news").

Subject to depict conceptually: {subject}

Visual contract (strict):
- Aspect ratio: 4:3 landscape.
- Style: Modern European quality newspaper spot illustration (like DIE ZEIT, The Economist, Monocle, or Il Post). Crisp fine-line ink architectural/editorial drawing with minimal flat risograph-style color accents. Calm, intelligent, uncluttered, well-centered, occupying roughly 65-75% of the frame with balanced breathing space around it.
- Strict color palette: Warm oat paper background (#F4EFEA), primary deep plum-black ink linework (#21172F), and very restrained spot accents in coral-pink (#FF4F87) and soft violet (#7C4DFF). Keep at least 80% of the image neutral oat paper and ink so it feels serene and editorial, never neon or busy.
- If the story involves a real politician or person, depict the story conceptually through institutions, architecture, podiums, chairs, documents, or symbolic objects rather than a recognizable portrait or face.
- STRICTLY NO text, NO letters, NO numbers, NO labels, NO watermarks, NO logos, NO party emblems, NO frames or borders around the edges."""


def slug(value: str) -> str:
    value = re.sub(r"[^a-zA-Z0-9]+", "-", value.lower()).strip("-")
    return value[:70] or "editorial-subject"


def load_api_key() -> str:
    key = os.environ.get("GOOGLE_API_KEY", "").strip()
    if key:
        return key
    if ENV_FALLBACK_PATH.is_file():
        for raw_line in ENV_FALLBACK_PATH.read_text(encoding="utf-8").splitlines():
            line = raw_line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, v = line.split("=", 1)
            if k.strip() == "GOOGLE_API_KEY":
                return v.strip().strip('"').strip("'")
    return ""


def generate_via_gemini(subject: str, api_key: str) -> tuple[Image.Image, str]:
    prompt = STYLE_TEMPLATE.format(subject=subject)
    payload = json.dumps({
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {
            "responseModalities": ["IMAGE"],
            "imageConfig": {"aspectRatio": "4:3"},
        },
    }).encode("utf-8")

    last_error = "No Gemini image model succeeded"
    for model in MODELS:
        url = f"{API_BASE}/{model}:generateContent?key={api_key}"
        req = Request(
            url,
            data=payload,
            headers={"Content-Type": "application/json", "Accept": "application/json"},
            method="POST",
        )
        try:
            with urlopen(req, timeout=90) as response:
                data = json.loads(response.read().decode("utf-8"))
        except (HTTPError, URLError, TimeoutError, OSError, ValueError) as exc:
            last_error = f"{model}: {str(exc).replace(api_key, '***')}"
            continue

        for candidate in data.get("candidates") or []:
            parts = (candidate.get("content") or {}).get("parts") or []
            for part in parts:
                inline = part.get("inlineData") or part.get("inline_data")
                if inline and inline.get("data"):
                    raw_bytes = base64.b64decode(inline["data"])
                    return Image.open(BytesIO(raw_bytes)).convert("RGB"), model
        last_error = f"{model}: response contained no inline image data"

    raise RuntimeError(last_error)


def frame_illustration(source: Image.Image, output: Path) -> None:
    """Normalize paper framing to a crisp 4:3 1200x900 WebP with balanced margins."""
    img = source.convert("RGB")
    w, h = img.size
    corner = img.getpixel((max(2, w // 40), max(2, h // 40)))
    bg_sample = Image.new("RGB", img.size, corner)
    diff = ImageChops.difference(img, bg_sample).convert("L")
    mask = diff.point(lambda p: 255 if p > 18 else 0)
    bbox = mask.getbbox()
    if bbox:
        left, top, right, bottom = bbox
        bw, bh = right - left, bottom - top
        if bw > w * 0.15 and bh > h * 0.15 and (bw < w * 0.84 or bh < h * 0.84):
            pad_x = int(bw * 0.16)
            pad_y = int(bh * 0.16)
            crop_l = max(0, left - pad_x)
            crop_t = max(0, top - pad_y)
            crop_r = min(w, right + pad_x)
            crop_b = min(h, bottom + pad_y)
            cropped = img.crop((crop_l, crop_t, crop_r, crop_b))
            cw, ch = cropped.size
            target_ratio = TARGET_SIZE[0] / TARGET_SIZE[1]
            cur_ratio = cw / ch
            if cur_ratio > target_ratio:
                new_w = cw
                new_h = int(round(cw / target_ratio))
            else:
                new_h = ch
                new_w = int(round(ch * target_ratio))
            padded = Image.new("RGB", (new_w, new_h), corner)
            padded.paste(cropped, ((new_w - cw) // 2, (new_h - ch) // 2))
            img = padded.resize(TARGET_SIZE, Image.Resampling.LANCZOS)
        else:
            img = ImageOps.fit(img, TARGET_SIZE, method=Image.Resampling.LANCZOS, centering=(0.5, 0.5))
    else:
        img = ImageOps.fit(img, TARGET_SIZE, method=Image.Resampling.LANCZOS, centering=(0.5, 0.5))

    output.parent.mkdir(parents=True, exist_ok=True)
    img.save(output, format="WEBP", quality=88, method=6)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--subject", required=True, help="Concise editorial subject slug/brief for the lead story")
    parser.add_argument("--date", required=True, help="YYYY-MM-DD")
    parser.add_argument("--from-image", help="Path to an already-generated raw illustration image to frame and export as WebP")
    parser.add_argument("--output-dir", default="assets/images/briefing/daily")
    parser.add_argument("--output-file", help="Optional explicit output WebP path (overrides --output-dir naming)")
    args = parser.parse_args()

    output = Path(args.output_file) if args.output_file else (
        Path(args.output_dir) / f"{args.date}-{slug(args.subject)}-editorial.webp"
    )

    if args.from_image:
        src_path = Path(args.from_image)
        if not src_path.is_file():
            print(json.dumps({"ok": False, "error": f"source image not found: {src_path}"}, ensure_ascii=False), file=sys.stderr)
            return 1
        frame_illustration(Image.open(src_path), output)
        print(json.dumps({
            "ok": True,
            "output_path": str(output),
            "subject_query": args.subject,
            "selection_mode": "editorial-illustration",
            "source_image": str(src_path),
        }, ensure_ascii=False))
        return 0

    try:
        api_key = load_api_key()
        if not api_key:
            raise RuntimeError("GOOGLE_API_KEY is not configured")
        image, used_model = generate_via_gemini(args.subject, api_key)
        frame_illustration(image, output)
        print(json.dumps({
            "ok": True,
            "output_path": str(output),
            "subject_query": args.subject,
            "selection_mode": "editorial-illustration",
            "model": used_model,
        }, ensure_ascii=False))
        return 0
    except Exception as primary_error:
        fallback = Path("assets/images/briefing/fallback-germany-editorial.webp")
        if not fallback.is_file():
            print(json.dumps({
                "ok": False,
                "error": str(primary_error),
                "subject_query": args.subject,
            }, ensure_ascii=False), file=sys.stderr)
            return 1
        output.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(fallback, output)
        print(json.dumps({
            "ok": True,
            "output_path": str(output),
            "subject_query": args.subject,
            "selection_mode": "generic-germany-fallback",
            "fallback_reason": str(primary_error),
        }, ensure_ascii=False))
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
