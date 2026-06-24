# Hex Mammoth — Carousel Render Server
 
A tiny always-on server that turns carousel **HTML into Instagram-ready PNG slides**
(1080×1350). It exists to solve one specific problem in the Hex Mammoth content
pipeline, explained below.
 
---
 
## Why this server exists (read this first, future me)
 
The content pipeline generates Instagram carousels as a single self-contained
**HTML file** (one swipeable design, all slides inside). To post them, each slide
must become a **1080×1350 PNG**. That conversion needs a real browser (Chromium)
driven by **Playwright** to screenshot each slide.
 
**The problem:** the pipeline runs in **Cowork**, whose sandbox blocks the Chromium
browser download at the network level (a server-side egress proxy that can't be
changed from our side). So Playwright can't run *inside* Cowork. Confirmed dead end
— not a config we can fix.
 
**The fix (this repo):** run the Playwright render step **here instead**, on a small
always-on server, using the official Microsoft Playwright Docker image (Chromium is
pre-installed in it). Cowork generates the HTML, sends it to this server over HTTP,
the server renders the PNGs and returns download links. Cowork saves them locally.
 
So the division of labor is:
 
```
Cowork (local)                    This server (Railway, cloud)
──────────────                    ────────────────────────────
reads the script from Notion
generates the carousel HTML
shows the preview
sends HTML  ───────────────────►  receives HTML
                                  runs Playwright + Chromium
                                  screenshots each slide → PNG
saves PNGs locally  ◄───────────  returns download links + a zip
```
 
---
 
## What's in this repo
 
| File | Purpose |
|------|---------|
| `main.py` | The FastAPI server. One endpoint, `/render`, does the work. |
| `Dockerfile` | Builds on `mcr.microsoft.com/playwright/python` — Chromium baked in, zero install fights. |
| `requirements.txt` | Python dependencies. |
 
(The Cowork-side helper that *calls* this server, `send_to_render.py`, lives in the
Cowork project, not here.)
 
---
 
## How to deploy (Railway)
 
1. Push these three files (`main.py`, `Dockerfile`, `requirements.txt`) to the root
   of a GitHub repo.
2. On [railway.app](https://railway.app): **New Project → Deploy from GitHub repo →**
   select this repo. Railway auto-detects the Dockerfile and builds it.
3. **Settings → Networking → Generate Domain** to get a public URL like
   `your-app.up.railway.app`.
4. Railway sets `PORT` and `RAILWAY_PUBLIC_DOMAIN` automatically — the code already
   reads them, so no manual env config is needed.
5. Test: open `https://your-app.up.railway.app/` — you should see
   `{"status":"ok",...}`.
---
 
## How to use it
 
### Endpoint: `POST /render`
 
Send JSON:
 
```json
{
  "html": "<full self-contained carousel HTML>",
  "total_slides": 7,
  "name": "jio-call-assistant"
}
```
 
Get back:
 
```json
{
  "job_id": "jio-call-assistant-1a2b3c4d",
  "slides": [
    "https://your-app.up.railway.app/files/jio-call-assistant-1a2b3c4d/slide_1.png",
    "..."
  ],
  "zip": "https://your-app.up.railway.app/files/jio-call-assistant-1a2b3c4d/all_slides.zip",
  "count": 7
}
```
 
Then download the PNGs (the Cowork helper does this automatically).
 
### Health check: `GET /`
Returns server status — useful to confirm it's awake.
 
---
 
## The HTML contract (important)
 
The server's export logic expects the HTML to contain the carousel-maker structure:
- `.ig-frame` — the 420px-wide frame (do **not** change this width; the 1080px
  export scales up from it)
- `.carousel-track` — the slide track it shifts to capture each slide
- `.carousel-viewport`, `.ig-header`, `.ig-dots`, `.ig-actions`, `.ig-caption`
The pipeline's carousel-maker produces exactly these. The server hides the IG
preview chrome (header/dots/actions/caption) before screenshotting, so the output
is just the clean slide.
 
**Images must be base64-embedded** in the HTML (`data:image/...;base64,...`). Local
file paths won't load on the server — it only has the HTML you send it.
 
---
 
## How the render works (technical note)
 
- Viewport is kept at **420×525** and scaled with `device_scale_factor ≈ 2.57`, so
  output is **1080×1350** without reflowing the layout (setting the viewport to
  1080 directly would shrink the fonts — don't).
- Waits 3s for Google Fonts to load before capturing.
- Disables the swipe animation, then steps the track one slide at a time, screen-
  shotting each.
---
 
## Cost / limits
 
- Runs on Railway. Free tier (~$5 usage/month) covers light posting volume; a render
  takes seconds. Heavier use → Railway hobby tier (~$5/month).
- Rendered files live in the container's `/tmp` and are served statically. They are
  **not permanent** — download them promptly (the Cowork helper does this right
  after rendering). A container restart clears them.
---
 
## Part of the Hex Mammoth pipeline
 
```
Source Vault → Information Research Log → Content Plan → Content Script
  (Layer 1)        (Layer 1)               (Layer 2)      (Layer 3)
                                                              │
                                              carousel HTML generated in Cowork
                                                              │
                                                       THIS SERVER renders → PNGs
```
