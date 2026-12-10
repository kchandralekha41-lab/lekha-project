# FINDORA — AI-Powered Lost & Found Detective

> **Tagline:** *Every Lost Item Has a Way Back Home.*

FINDORA is a lightweight, full-stack, multi-agent AI web application built for campus lost-and-found recovery. Four collaborating AI agents—**Report Investigator**, **Visual Detective**, **Ownership Verification Agent**, and **Recovery Coordinator**—work together to analyze images and descriptions, build Explainable AI Digital Detective Case Files, verify rightful ownership before any handover, and track recovery end-to-end.

---

## Core Architecture & Stack

- **Frontend:** HTML5, CSS3 (Dark Navy / Electric Purple / Cyan Glassmorphism), Vanilla JavaScript (`app.js`, `dashboard.js`, `admin.js`), Custom SVG Logo & Interactive Campus Radar
- **Backend:** Python 3.12 + Flask
- **Database:** SQLite (`findora.db` auto-initialized on first run)
- **AI & Image Intelligence:**
  - Pillow (`64-bit dHash` perceptual structure hash, 64-bin weighted RGB color histogram, dominant color extraction, automatic image resize/compression)
  - Corpus TF-IDF cosine similarity + token Jaccard + fuzzy sequence matching
  - Campus Zone spatial proximity & temporal plausibility scoring
  - Heuristic suspicious-report & low-alignment claim detection

---

## Four Collaborating AI Agents

1. **Agent 1 — Report Investigator (`agents/investigator.py`)**
   Validates lost/found submissions, extracts normalized keywords and color cues, and runs suspicious-report heuristics (future dates, duplicate spam, promotional patterns, vague high-value entries).
2. **Agent 2 — Visual Detective (`agents/visual_detective.py`)**
   Compares uploaded item photos (color histogram + perceptual dHash + aspect ratio) and item descriptions, category, date timeline, campus zone proximity, and unique characteristics to compute a weighted **Confidence Score** and **Explainable AI breakdown**.
3. **Agent 3 — Ownership Verification Agent (`agents/verification_agent.py`)**
   Generates 3 private verification questions from hidden/unique item details and evaluates claimant answers before allowing any contact unlock or handover.
4. **Agent 4 — Recovery Coordinator (`agents/recovery_coordinator.py`)**
   Creates **Digital Detective Case Files** (`CASE-FD-XXXX`), sends real-time notifications, coordinates safe campus handovers, and tracks recovery completion.

---

## Installation & Running Instructions

### 1. Clone and create a virtual environment
```bash
git clone <your-repo-url>
cd findora
python -m venv .venv
```

Activate the virtual environment:
- **Windows (PowerShell):**
  ```powershell
  .\.venv\Scripts\Activate.ps1
  ```
- **macOS / Linux:**
  ```bash
  source .venv/bin/activate
  ```

### 2. Install dependencies
```bash
pip install -r requirements.txt
```

### 3. Run the application
```bash
python app.py
```

Open **http://127.0.0.1:5000** in your browser.

> On first startup, FINDORA automatically creates `findora.db`, seeds clearly labeled **Demo Mode** accounts and sample campus items, and generates tiny procedural sample illustrations (< 8 KB each) under `static/uploads/`.

---

## Demo Mode Accounts (Hackathon Testing)

| Role | Name | Email | Password |
| :--- | :--- | :--- | :--- |
| Student A | Aarav Mehta | `aarav@campus.edu` | `student123` |
| Student B | Priya Nair | `priya@campus.edu` | `student123` |
| Student C | Rohan Verma | `rohan@campus.edu` | `student123` |
| Admin | Inspector Maya Rao | `admin@findora.edu` | `admin123` |

*(You can also register fresh student accounts anytime via **Register**.)*

---

## Live Demonstration Walkthrough (Blue Backpack Scenario)

1. Sign in as **Student A (Aarav)** via **Demo Mode** (or register a student).
2. Click **+ Report Lost**, upload a blue backpack photo (or click **Demo Mode: Prefill Lost Blue Backpack**), and submit.
3. Switch to **Student B (Priya)**, click **+ Report Found**, upload a similar blue backpack photo (or click **Demo Mode: Prefill Found Blue Backpack**), and submit.
4. Watch **Agent 1** & **Agent 2** immediately create a **Digital Detective Case File** (`CASE-FD-XXXX`) with a high confidence score and Explainable AI breakdown.
5. Switch back to **Student A (Aarav)**, open the Case File, click **Start Ownership Verification Challenge**, and answer the 3 private verification questions.
6. Switch to **Student B (Priya)** (the Finder) or **Admin**, inspect the AI alignment score & answers, and click **Approve Ownership**.
7. Schedule a campus handover location/time and click **Mark Item Recovered** to complete the recovery tracker.

---

## Privacy & Repository Size Guardrails

- Reporter emails, phone numbers, and `private_secret` verification clues are hidden until ownership is verified.
- `.venv/`, `__pycache__/`, `*.db`, `.secret_key`, and user-uploaded images are excluded via `.gitignore` to keep the repository well under the 10 MB GitHub limit.
