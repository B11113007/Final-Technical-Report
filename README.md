# StudioQuest — Architectural Code Micro-Learning Platform

StudioQuest bridges architecture studio briefs with Taiwan Architect Licensing Exam (MOEX) past questions through a deterministic PDF parser, proportional 4-phase weekly mapping (`S1_Site` → `S4_Detail`), and a 5-slot weighted recommendation engine backed by 650 curated exam questions.

## Features

- **650 Curated MOEX Questions (`studioquest.db`):** Cleaned from 720 raw exam questions across Years 110, 113, and 114 (excluding 61 diagram-only and 9 heavy-calculation items), paired with verified official answer keys.
- **Deterministic Studio Brief PDF Parser:** Uses `pdfplumber` + negation-aware keyword scoring (zero LLM API at runtime) to extract project title, 24 official Taiwan building typologies (`A1–I`), schedule length, and spatial feature flags.
- **Proportional 4-Phase Schedule Mapping:** Seamlessly maps `4`, `8`, or `16`-week studios into `S1_Site`, `S2_Grid`, `S3_Plan`, and `S4_Detail`.
- **5-Slot Recommendation Engine & Soft Decay:** Balances Building Regulation, Construction, MEP/Environmental Control, Structural Systems, and Practical Trivia with typology (`5×`), material (`4×`), and spatial-flag (`3×`) boosts plus non-zero anti-repetition decay (`0.15^k`) and per-pool cycle reset.

## Quick Start (Local)

```bash
pip install -r requirements.txt
uvicorn main:app --host 127.0.0.1 --port 8001
```

Then open **http://127.0.0.1:8001/** (or `http://127.0.0.1:8001/app`).

## Public Cloud Deployment (Render — Free Tier)

Because StudioQuest runs a Python FastAPI backend + SQLite database, static hosts like GitHub Pages cannot execute the API. You can deploy the full working site in ~2 minutes using the included `render.yaml`:

1. Sign in to [Render.com](https://render.com) with GitHub.
2. Click **New + → Blueprint** (or **Web Service**), connect `B11113007/Final-Technical-Report`, and confirm `render.yaml`.
3. Wait for build & startup — Render will provide a public `https://studioquest-xxxx.onrender.com` URL that anyone can open directly in their browser.
