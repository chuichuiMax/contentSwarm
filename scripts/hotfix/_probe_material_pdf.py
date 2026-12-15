#!/usr/bin/env python3
"""Print title-band text and red shapes from the materials PDF."""
from __future__ import annotations

import json

import fitz

path = "/tmp/material.pdf"
doc = fitz.open(path)
rows = []
for index, page in enumerate(doc, start=1):
    shapes = []
    for drawing in page.get_drawings():
        fill = drawing.get("fill")
        rect = drawing.get("rect")
        if not fill or rect is None or rect.width < page.rect.width * 0.35:
            continue
        red, green, blue = fill[:3]
        if not (red > 0.55 and green < 0.35 and blue < 0.35 and red > green + 0.25):
            continue
        texts = []
        for block in page.get_text("dict").get("blocks") or []:
            if block.get("type") != 0:
                continue
            for line in block.get("lines") or []:
                for span in line.get("spans") or []:
                    span_rect = fitz.Rect(span["bbox"])
                    if rect.intersects(span_rect):
                        texts.append((span["bbox"][0], span.get("text") or ""))
        texts.sort()
        shapes.append(
            {
                "x": round(rect.x0, 1),
                "y": round(rect.y0, 1),
                "y1": round(rect.y1, 1),
                "w": round(rect.width, 1),
                "text": "".join(item[1] for item in texts),
            }
        )
    hits = []
    for word in ("墙漆", "秋叶原", "德优", "巴西LP", "固特邦", "海螺"):
        for found in page.search_for(word):
            hits.append({"word": word, "x": round(found.x0, 1), "y": round(found.y0, 1)})
    rows.append({"page": index, "width": round(page.rect.width, 1), "height": round(page.rect.height, 1), "shapes": shapes, "hits": hits[:12]})
print(json.dumps({"pages": len(doc), "rows": rows}, ensure_ascii=True))
