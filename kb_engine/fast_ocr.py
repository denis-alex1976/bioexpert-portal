import io, os, time, subprocess
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import List, Tuple
import numpy as np
from PIL import Image

def is_decorative_or_non_text_image(img: Image.Image) -> bool:
    w, h = img.size
    if w < 250 or h < 250:
        return True
    hsv = np.asarray(img.convert('HSV'), dtype=np.float32)
    sat_ratio = float(np.mean(hsv[:, :, 1] > 90.0))
    if sat_ratio > 0.55:
        return True
    gray = np.asarray(img.convert('L'), dtype=np.float32)
    gx = np.abs(np.diff(gray, axis=1))
    sharp_edges = float(np.mean(gx > 45.0))
    return sharp_edges < 0.012

def _ocr_single_png(args: Tuple[int, bytes, str, str]) -> Tuple[int, str]:
    pno, png_bytes, tess_exe, psm = args
    im = Image.open(io.BytesIO(png_bytes))
    if is_decorative_or_non_text_image(im):
        return pno, ''
    cmd = [tess_exe, 'stdin', 'stdout', '-l', 'rus+eng', '--oem', '1', '--psm', psm]
    try:
        r = subprocess.run(cmd, input=png_bytes, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=25, creationflags=0x08000000)
        return pno, r.stdout.decode('utf-8', errors='ignore').strip()
    except Exception:
        return pno, ''

def parallel_ocr_page_images(page_items: List[Tuple[int, bytes, bool]], tess_exe: str, workers: int = 4) -> dict:
    tasks = [(pno, b, tess_exe, '6' if is_tbl else '3') for pno, b, is_tbl in page_items]
    out = {}
    with ThreadPoolExecutor(max_workers=max(1, min(6, workers))) as ex:
        for pno, txt in ex.map(_ocr_single_png, tasks):
            out[pno] = txt
    return out
