# StudioQuest — Architectural Code Micro-Learning & Studio Classroom

StudioQuest bridges architecture studio briefs with Taiwan Architect Licensing Exam (MOEX) past questions through a deterministic PDF parser, proportional 4-phase weekly mapping (`S1_Site` → `S4_Detail`), a 5-slot weighted recommendation engine backed by 650 curated exam questions, and a tamper-proof multi-user classroom community.

## Key Capabilities

- **Tamper-Proof Cloud Auth (Zero `localStorage`):** `HttpOnly` session cookies (`PBKDF2-HMAC-SHA256` passwords + SHA-256 server tokens), Student & Teacher roles, server-graded XP, and server-enforced `1/day` streak tracking.
- **650 Curated MOEX Questions (`studioquest.db` / PostgreSQL):** Cleaned from 720 raw exam questions across Years 110, 113, and 114 (excluding 61 diagram-only and 9 heavy-calculation items), paired with verified official answer keys.
- **Deterministic Studio Brief PDF Parser:** Uses `pdfplumber` + negation-aware keyword scoring (zero LLM API at runtime) to extract project title, 24 official Taiwan building typologies (`A1–I`), schedule length, and spatial feature flags.
- **5-Slot Recommendation Engine & Soft Decay:** Balances Building Regulation, Construction, MEP/Environmental Control, Structural Systems, and Practical Trivia with typology (`5×`), material (`4×`), and spatial-flag (`3×`) boosts plus non-zero anti-repetition decay (`0.15^k`) and per-pool cycle reset.
- **Studio Classroom Community & Mistake Analytics:**
  - **Teachers:** Create classrooms with 6-character invite codes, inspect live **Cohort Mistake Analytics** (subject error rates, phase breakdown, top most-missed questions, and student roster), and view the live leaderboard.
  - **Students:** Join classrooms by invite code (`ARCH26` demo), compete on live **Streak 🔥 & XP Leaderboards**, save cloud bookmarks, and review checklists across any device.

## Quick Start (Local)

```bash
pip install -r requirements.txt
uvicorn main:app --host 127.0.0.1 --port 8001
```

Then open **http://127.0.0.1:8001/** (or `http://127.0.0.1:8001/app`).
Built-in demo accounts (`password: demo1234`, classroom code `ARCH26`):
- **Student:** `student@studioquest.edu`
- **Teacher:** `teacher@studioquest.edu`

## Public Cloud Deployment (Render Web Service + Free PostgreSQL)

`render.yaml` provisions both the Python FastAPI web service and Render's managed PostgreSQL database (`studioquest-db`), auto-seeding the 650 questions and demo cohort on first boot.
