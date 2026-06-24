"""
Hex Mammoth Carousel Render Server
----------------------------------
Receives carousel HTML, exports each slide as a 1080x1350 PNG using Playwright,
and returns downloadable links (individual PNGs + a zip of all slides).

Deploy on Railway using the official Microsoft Playwright image (Chromium baked in).
"""

import asyncio
import io
import os
import shutil
import uuid
import zipfile
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
from playwright.async_api import async_playwright

app = FastAPI(title="Hex Mammoth Carousel Render Server")

# Where rendered slides are stored (served statically so they're downloadable)
OUTPUT_ROOT = Path("/tmp/carousels")
OUTPUT_ROOT.mkdir(parents=True, exist_ok=True)
app.mount("/files", StaticFiles(directory=str(OUTPUT_ROOT)), name="files")

# Export geometry — must match the carousel HTML's .ig-frame (420px wide, 4:5)
VIEW_W = 420
VIEW_H = 525
SCALE = 1080 / 420  # device scale factor -> 1080x1350 output, no reflow

# Public base URL of this server (Railway sets RAILWAY_PUBLIC_DOMAIN automatically)
def base_url() -> str:
    domain = os.environ.get("RAILWAY_PUBLIC_DOMAIN")
    if domain:
        return f"https://{domain}"
    # fallback for local testing
    port = os.environ.get("PORT", "8080")
    return f"http://localhost:{port}"


class RenderRequest(BaseModel):
    html: str                      # the full self-contained carousel HTML
    total_slides: int              # how many slides to export
    name: str = "carousel"         # used to name the output folder/files


@app.get("/")
def health():
    return {"status": "ok", "service": "carousel-render", "view": f"{VIEW_W}x{VIEW_H}", "scale": SCALE}


@app.post("/render")
async def render(req: RenderRequest):
    if req.total_slides < 1 or req.total_slides > 20:
        raise HTTPException(status_code=400, detail="total_slides must be between 1 and 20")

    # one folder per job
    job_id = f"{_slug(req.name)}-{uuid.uuid4().hex[:8]}"
    job_dir = OUTPUT_ROOT / job_id
    job_dir.mkdir(parents=True, exist_ok=True)

    try:
        await _export_slides(req.html, req.total_slides, job_dir)
    except Exception as e:
        shutil.rmtree(job_dir, ignore_errors=True)
        raise HTTPException(status_code=500, detail=f"render failed: {e}")

    # build a zip of all slides
    zip_path = job_dir / "all_slides.zip"
    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as zf:
        for i in range(1, req.total_slides + 1):
            png = job_dir / f"slide_{i}.png"
            if png.exists():
                zf.write(png, arcname=png.name)

    b = base_url()
    slide_links = [f"{b}/files/{job_id}/slide_{i}.png" for i in range(1, req.total_slides + 1)]
    return JSONResponse({
        "job_id": job_id,
        "slides": slide_links,
        "zip": f"{b}/files/{job_id}/all_slides.zip",
        "count": req.total_slides,
    })


@app.get("/zip/{job_id}")
def download_zip(job_id: str):
    zip_path = OUTPUT_ROOT / job_id / "all_slides.zip"
    if not zip_path.exists():
        raise HTTPException(status_code=404, detail="job not found")
    return FileResponse(str(zip_path), media_type="application/zip", filename=f"{job_id}.zip")


async def _export_slides(html: str, total: int, out_dir: Path):
    """The exact export logic from the carousel instructions, server-side."""
    async with async_playwright() as p:
        browser = await p.chromium.launch(args=["--no-sandbox"])
        page = await browser.new_page(
            viewport={"width": VIEW_W, "height": VIEW_H},
            device_scale_factor=SCALE,
        )
        await page.set_content(html, wait_until="networkidle")
        await page.wait_for_timeout(3000)  # let Google Fonts load

        # strip the IG preview chrome so only the slide viewport remains
        await page.evaluate("""() => {
            document.querySelectorAll('.ig-header,.ig-dots,.ig-actions,.ig-caption')
                .forEach(el => el.style.display = 'none');
            const frame = document.querySelector('.ig-frame');
            if (frame) frame.style.cssText =
                'width:420px;height:525px;max-width:none;border-radius:0;box-shadow:none;overflow:hidden;margin:0;';
            const viewport = document.querySelector('.carousel-viewport');
            if (viewport) viewport.style.cssText =
                'width:420px;height:525px;aspect-ratio:unset;overflow:hidden;cursor:default;';
            document.body.style.cssText = 'padding:0;margin:0;display:block;overflow:hidden;';
        }""")
        await page.wait_for_timeout(500)

        for i in range(total):
            await page.evaluate("""(idx) => {
                const track = document.querySelector('.carousel-track');
                if (track) {
                    track.style.transition = 'none';
                    track.style.transform = 'translateX(' + (-idx * 420) + 'px)';
                }
            }""", i)
            await page.wait_for_timeout(400)
            await page.screenshot(
                path=str(out_dir / f"slide_{i+1}.png"),
                clip={"x": 0, "y": 0, "width": VIEW_W, "height": VIEW_H},
            )

        await browser.close()


def _slug(name: str) -> str:
    keep = "".join(c if c.isalnum() else "-" for c in name.lower())
    return "-".join(part for part in keep.split("-") if part)[:40] or "carousel"


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=int(os.environ.get("PORT", "8080")))
