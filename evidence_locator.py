"""
PDF/网页证据定位工具。

巨潮 PDF 采用按需下载、按页渲染和本地高亮截图；东方财富先提供来源字段摘要和可点击来源页。
"""

from __future__ import annotations

import hashlib
import re
from pathlib import Path
from urllib.parse import quote

import requests
from PIL import Image, ImageDraw

from config import ONLINE_TIMEOUT


CACHE_DIR = Path(__file__).with_name(".cache") / "evidence"
PDF_DIR = CACHE_DIR / "pdfs"
IMAGE_DIR = CACHE_DIR / "images"

_PDF_CACHE: dict[str, Path] = {}
_EVIDENCE_CACHE: dict[tuple, list[dict]] = {}

_ALIASES = {
    "营业总收入": ["营业总收入"],
    "营业收入": ["营业收入", "主营业务收入"],
    "净利润": ["归属于上市公司股东的净利润", "归属于母公司所有者的净利润", "净利润"],
    "归母净利润": ["归属于上市公司股东的净利润", "归属于母公司所有者的净利润"],
    "扣非净利润": ["扣除非经常性损益后的净利润", "扣除非经常性损益后归属于上市公司股东的净利润"],
    "经营现金流": ["经营活动产生的现金流量净额"],
    "毛利率": ["毛利率"],
    "ROE": ["加权平均净资产收益率", "净资产收益率"],
    "资产负债率": ["资产负债率"],
    "总资产": ["总资产", "资产总额"],
    "净资产": ["归属于上市公司股东的净资产", "净资产"],
}


def locate_cninfo_pdf_evidence(
    pdf_url: str,
    indicator: str,
    official_value=None,
    claimed_value: str = "",
    source_title: str = "",
    max_hits: int = 6,
) -> list[dict]:
    if not pdf_url:
        return []

    cache_key = (pdf_url, indicator, str(official_value), claimed_value, max_hits)
    if cache_key in _EVIDENCE_CACHE:
        return _EVIDENCE_CACHE[cache_key]

    try:
        import fitz
    except ImportError:
        return [{
            "error": "缺少 PyMuPDF 依赖，无法渲染 PDF 证据截图。请安装：python3 -m pip install PyMuPDF"
        }]

    pdf_path = _download_pdf(pdf_url)
    if not pdf_path:
        return [{"error": "PDF 下载失败，暂时无法生成高亮证据。"}]

    aliases = _indicator_aliases(indicator)
    value_tokens = _value_tokens(official_value, claimed_value)
    evidence = []

    doc = fitz.open(str(pdf_path))
    try:
        for page_index in range(len(doc)):
            page = doc[page_index]
            hits = _find_page_hits(page, aliases, value_tokens)
            if not hits:
                continue
            image_path = _render_highlighted_page(page, pdf_url, page_index, hits)
            evidence.append({
                "source_title": source_title,
                "pdf_url": pdf_url,
                "page": page_index + 1,
                "page_url": f"{pdf_url}#page={page_index + 1}",
                "hit_count": len(hits),
                "snippet": _compact_snippets([hit["text"] for hit in hits]),
                "image_path": str(image_path),
            })
            if len(evidence) >= max_hits:
                break
    finally:
        doc.close()

    if not evidence:
        evidence = [{
            "pdf_url": pdf_url,
            "page_url": pdf_url,
            "error": "已找到巨潮 PDF，但未能自动定位到对应指标行。建议打开原 PDF 后用浏览器搜索指标名称或数值。"
        }]

    _EVIDENCE_CACHE[cache_key] = evidence
    return evidence


def build_eastmoney_evidence(result: dict) -> list[dict]:
    rows = []
    for item in result.get("cross_validation", []) or []:
        url = item.get("source_url", "")
        if item.get("is_pdf") or not url:
            continue
        rows.append({
            "source_name": item.get("source_name", "东方财富"),
            "source_url": url,
            "value": item.get("value"),
            "unit": item.get("unit", ""),
            "matched": item.get("matched", True),
        })
    if not rows and result.get("source_url"):
        rows.append({
            "source_name": result.get("source", "东方财富"),
            "source_url": result.get("source_url"),
            "value": result.get("official_value"),
            "unit": result.get("official_unit", ""),
            "matched": True,
        })
    return rows


def _download_pdf(pdf_url: str) -> Path | None:
    if pdf_url in _PDF_CACHE:
        return _PDF_CACHE[pdf_url]

    PDF_DIR.mkdir(parents=True, exist_ok=True)
    filename = hashlib.sha1(pdf_url.encode("utf-8")).hexdigest() + ".pdf"
    path = PDF_DIR / filename
    if path.exists() and path.stat().st_size > 0:
        _PDF_CACHE[pdf_url] = path
        return path

    resp = requests.get(
        pdf_url,
        headers={"User-Agent": "Mozilla/5.0"},
        timeout=max(ONLINE_TIMEOUT, 20),
    )
    resp.raise_for_status()
    if not resp.content.startswith(b"%PDF"):
        return None
    path.write_bytes(resp.content)
    _PDF_CACHE[pdf_url] = path
    return path


def _indicator_aliases(indicator: str) -> list[str]:
    name = (indicator or "").strip()
    if name in _ALIASES:
        return _ALIASES[name]
    if "扣非" in name:
        return _ALIASES["扣非净利润"]
    if "归母" in name or "归属于" in name:
        return _ALIASES["归母净利润"]
    if "营收" in name or "收入" in name:
        return _ALIASES["营业收入"]
    if "现金流" in name:
        return _ALIASES["经营现金流"]
    return [name] if name else []


def _value_tokens(official_value, claimed_value: str) -> list[str]:
    tokens = []
    for value in (official_value, _first_number(claimed_value)):
        if value is None:
            continue
        try:
            num = float(value)
        except (TypeError, ValueError):
            continue
        tokens.extend([
            f"{num:.2f}".rstrip("0").rstrip("."),
            f"{num:,.2f}".rstrip("0").rstrip("."),
            f"{num * 10000:.2f}".rstrip("0").rstrip("."),
            f"{num * 10000:,.2f}".rstrip("0").rstrip("."),
            f"{num * 100000000:.2f}".rstrip("0").rstrip("."),
            f"{num * 100000000:,.2f}".rstrip("0").rstrip("."),
        ])
    return list(dict.fromkeys(token for token in tokens if token))


def _first_number(text: str) -> float | None:
    match = re.search(r"[-+]?\d+(?:,\d{3})*(?:\.\d+)?", text or "")
    if not match:
        return None
    return float(match.group(0).replace(",", ""))


def _find_page_hits(page, aliases: list[str], value_tokens: list[str]) -> list[dict]:
    rows = []
    text_dict = page.get_text("dict")
    for block in text_dict.get("blocks", []):
        for line in block.get("lines", []):
            spans = line.get("spans", [])
            text = "".join(span.get("text", "") for span in spans).strip()
            compact = text.replace(" ", "")
            if not compact:
                continue
            alias_hit = [alias for alias in aliases if alias and alias in compact]
            if not alias_hit:
                continue
            value_hit = _line_has_value(compact, value_tokens)
            if value_tokens and not value_hit and len(rows) >= 2:
                continue
            bbox = _union_bbox([span.get("bbox") for span in spans if span.get("bbox")])
            if bbox:
                rows.append({"bbox": bbox, "text": text, "score": 2 if value_hit else 1})

    rows.sort(key=lambda item: item["score"], reverse=True)
    return _dedupe_hits(rows[:6])


def _line_has_value(compact_line: str, value_tokens: list[str]) -> bool:
    normalized = compact_line.replace(",", "")
    return any(token.replace(",", "") in normalized for token in value_tokens)


def _union_bbox(boxes: list[tuple]) -> tuple | None:
    if not boxes:
        return None
    x0 = min(box[0] for box in boxes)
    y0 = min(box[1] for box in boxes)
    x1 = max(box[2] for box in boxes)
    y1 = max(box[3] for box in boxes)
    return (x0, y0, x1, y1)


def _dedupe_hits(rows: list[dict]) -> list[dict]:
    deduped = []
    for row in rows:
        _, y0, _, y1 = row["bbox"]
        if any(abs(y0 - existing["bbox"][1]) < 3 and abs(y1 - existing["bbox"][3]) < 3 for existing in deduped):
            continue
        deduped.append(row)
    return deduped


def _render_highlighted_page(page, pdf_url: str, page_index: int, hits: list[dict]) -> Path:
    IMAGE_DIR.mkdir(parents=True, exist_ok=True)
    seed = hashlib.sha1(f"{pdf_url}:{page_index}:{hits}".encode("utf-8")).hexdigest()
    image_path = IMAGE_DIR / f"{seed}.png"
    if image_path.exists():
        return image_path

    zoom = 1.7
    pix = page.get_pixmap(matrix=__import__("fitz").Matrix(zoom, zoom), alpha=False)
    image = Image.frombytes("RGB", [pix.width, pix.height], pix.samples)
    draw = ImageDraw.Draw(image, "RGBA")
    for hit in hits:
        x0, y0, x1, y1 = hit["bbox"]
        rect = (x0 * zoom - 4, y0 * zoom - 4, x1 * zoom + 4, y1 * zoom + 4)
        draw.rectangle(rect, fill=(255, 214, 64, 60), outline=(255, 77, 77, 255), width=4)
    image.save(image_path)
    return image_path


def _compact_snippets(snippets: list[str]) -> str:
    clean = []
    for snippet in snippets:
        text = re.sub(r"\s+", " ", snippet).strip()
        if text and text not in clean:
            clean.append(text[:240])
    return " / ".join(clean)


def cninfo_search_url(stock_code: str, title: str = "") -> str:
    keyword = quote(title or "年度报告")
    return f"http://www.cninfo.com.cn/new/disclosure/stock?stockCode={stock_code}#latestAnnouncement?keyword={keyword}"
