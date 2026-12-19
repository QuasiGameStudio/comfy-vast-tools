import csv
import io
from pathlib import Path
from typing import Dict, Iterable, List, Optional

NEGATIVE_PROMPT = (
    "low quality, blur, deformed, ugly, bad anatomy, extra limbs, text, "
    "watermark, signature, anime, cartoon, illustration, 3d render, "
    "oversaturated, cartoonish"
)

PROMPT_KEYS = ("prompt", "positive_prompt", "positive", "text")
NEGATIVE_KEYS = ("negative_prompt", "negative", "neg")


def _norm(value: object) -> str:
    return str(value or "").strip().lower().replace(" ", "_")


def _cell(row: Dict[str, object], keys: Iterable[str]) -> str:
    for key in keys:
        if key in row and str(row[key]).strip():
            return str(row[key]).strip()
    return ""


def _as_int(value: object, default: int) -> int:
    text = str(value or "").strip()
    if not text:
        return default
    return int(float(text))


def _as_float(value: object, default: float) -> float:
    text = str(value or "").strip()
    if not text:
        return default
    return float(text)


def _normalize_row(raw: Dict[str, object]) -> Dict[str, object]:
    return {_norm(key): value for key, value in raw.items() if _norm(key)}


def _row_to_prompt(raw: Dict[str, object], index: int) -> Optional[Dict]:
    row = _normalize_row(raw)
    prompt = _cell(row, PROMPT_KEYS)
    if not prompt:
        return None
    seed_text = str(row.get("seed", "")).strip()
    return {
        "prompt": prompt,
        "negative_prompt": _cell(row, NEGATIVE_KEYS) or NEGATIVE_PROMPT,
        "width": _as_int(row.get("width"), 1024),
        "height": _as_int(row.get("height"), 1792),
        "steps": _as_int(row.get("steps"), 25),
        "cfg": _as_float(row.get("cfg"), 1.0),
        "sampler": str(row.get("sampler") or "euler").strip() or "euler",
        "scheduler": str(row.get("scheduler") or "simple").strip() or "simple",
        "seed": int(float(seed_text)) if seed_text else -1,
        "row": index,
    }


def _load_csv(content: bytes) -> List[Dict[str, object]]:
    text = content.decode("utf-8-sig")
    reader = csv.DictReader(io.StringIO(text))
    if not reader.fieldnames:
        raise ValueError("CSV tidak punya header. Kolom wajib: prompt")
    return [dict(row) for row in reader]


def _load_xlsx(content: bytes) -> List[Dict[str, object]]:
    try:
        from openpyxl import load_workbook
    except ImportError as exc:
        raise RuntimeError("openpyxl belum terpasang. Jalankan install_deps.sh") from exc

    workbook = load_workbook(io.BytesIO(content), read_only=True, data_only=True)
    sheet = workbook.active
    rows = sheet.iter_rows(values_only=True)
    try:
        headers = next(rows)
    except StopIteration as exc:
        raise ValueError("Excel kosong") from exc

    fieldnames = [_norm(header) for header in headers]
    if "prompt" not in fieldnames and not any(key in fieldnames for key in PROMPT_KEYS):
        raise ValueError("Excel harus punya kolom prompt")

    parsed = []
    for values in rows:
        parsed.append({fieldnames[i]: values[i] if i < len(values) else "" for i in range(len(fieldnames))})
    return parsed


def load_prompts_from_bytes(filename: str, content: bytes) -> List[Dict]:
    suffix = Path(filename or "").suffix.lower()
    if suffix == ".csv":
        raw_rows = _load_csv(content)
    elif suffix in {".xlsx", ".xlsm"}:
        raw_rows = _load_xlsx(content)
    else:
        raise ValueError("File harus .csv atau .xlsx")

    prompts = []
    for index, raw in enumerate(raw_rows, start=2):
        item = _row_to_prompt(raw, index)
        if item:
            prompts.append(item)

    if not prompts:
        raise ValueError("Tidak ada baris prompt yang valid")
    return prompts
