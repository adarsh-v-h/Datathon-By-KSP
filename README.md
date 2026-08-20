# KSP Crime Intelligence Chatbot

A high-performance natural language crime intelligence platform for Karnataka State Police. Officers ask questions in plain English or Kannada, the system converts them to optimized MySQL queries using an LLM, executes them against the crime database, and streams formatted executive briefs with interactive tabular results.

> See [Docs.md](docs/support_documents/Docs.md) for full technical documentation — every file, function, C++ extension, serverless microservice, and data flow.

---

## Technical Highlights & Architecture Overview

1. **High-Performance Hybrid Serverless Architecture**:
   - **FastAPI Container Gateway (Zoho Catalyst AppSail)**: Handles REST/SSE API traffic, JWT authentication, RBAC, and pipeline orchestration.
   - **Serverless Microservices (Zoho Catalyst Advanced I/O Functions)**:
     - **`pdf_exporter`** (Node18 / `pdfkit`): Isolated serverless function for high-memory PDF document exports.
     - **`analytics_builder`** (Node18 / `mysql2`): Standalone serverless function that connects to AWS RDS MySQL, runs 6 heavy analytical aggregations every 4 hours, and writes pre-computed JSON into Catalyst Cache.
   - **C++20 High-Speed Native Extensions (`TOWARDS THE FUTURE / native_sources`)**:
     - `native_station_scope.so`: C++ AST parsing & station security boundary SQL injection ($\sim 0.001\text{ ms}$).
     - `native_toon.so`: 128-bit SIMD `memchr` quote scanning & `std::to_chars` TOON prompt encoder ($\sim 1.8\text{ ms}$).
     - `native_speech_normalizer.so`: C++ text normalizer & number-to-words converter ($\sim 0.001\text{ ms}$).

2. **Dedicated 3-Segment Catalyst Cache Isolation Topology**:
   - **`CACHE_SEGMENT_SECURITY`**: Tracks failed login attempt counters and Google reCAPTCHA lockout state. Isolated from heavy data writes so security counters are never evicted by LRU sweeps.
   - **`CACHE_SEGMENT_AI_LIMITS`**: Shared station daily AI token budgets and keep-warm execution locks.
   - **`CACHE_SEGMENT_PRECOMPUTE`**: Large pre-computed JSON payloads (`analytics_dashboard_data`, 45 KB & `intelligence_ticker_data`, 8 KB).

3. **Multi-Layered Authentication & Security**:
   - **Composite IP + Badge Lockout**: Rate limits attempts by `(Client_IP + Badge_Number)` fingerprint to prevent Denial-of-Service (DoS) on officers.
   - **Google reCAPTCHA v2 / v3 Integration**: Automatically enforces CAPTCHA verification after 3 failed login attempts and triggers progressive lockout after 10.
   - **Perimeter Proxy Blocking**: Detects and drops malicious proxy and Tor exit node connections with HTTP 403.

4. **Zero-Overhead Catalyst Background Crons**:
   - Removed all container `while True: await asyncio.sleep()` timer loops from AppSail container lifespan.
   - Background tasks run via 3 automated Catalyst Crons:
     - `ModelWarmupCron` (Every 5 mins) → `POST /internal/warm`
     - `Ticker_build` (Every 2 hours) → `POST /internal/ticker_build`
     - `Analytics_build` (Every 4 hours) → `POST /server/analytics_builder/`

---

## Tech Stack

| Layer | Technology |
|-------|-----------|
| **Backend Gateway** | Python 3.10 (Catalyst AppSail), FastAPI, uvicorn |
| **Native Accelerators** | C++20 Shared Binaries (`native_toon.so`, `native_station_scope.so`, `native_speech_normalizer.so`) |
| **Serverless Functions** | Node18 Advanced I/O Functions (`pdf_exporter`, `analytics_builder`) |
| **Frontend** | React 18, Vite 5, Google reCAPTCHA v2/v3 |
| **Relational DB** | AWS RDS MySQL 8.0 (ap-south-1 Mumbai) |
| **Distributed Cache** | Zoho Catalyst Cache (3-Segment Isolation: Security, AI Limits, Precompute) |
| **LLM Engine** | Zoho Catalyst QuickML — GLM-4.7-Flash (`crm-di-glm47b_30b_it` and `qwen2.5-7b-vl`) |
| **AI Voice & Speech** | Zoho Catalyst Zia (STT, TTS, Translate) |
| **Chat Session Store** | Zoho Catalyst NoSQL Datastore (`nosqltable`) |
| **Object Storage** | Zoho Catalyst Stratus (`object-bucket-development.zohostratus.in`) |

---

## Project Structure

```
├── .env.example                 # Environment variable template
├── .env                         # Runtime config + secrets
├── docker-compose.yml           # Local dev: backend + frontend + test runner
├── start.sh                     # One-command local start
├── deploy.sh                    # One-command Catalyst deploy
├── catalyst.json                # Catalyst resource map (AppSail + Client + Functions)
├── requirements.txt             # Backend dependencies
├── pytest.ini                   # Test configuration
│
├── functions/                   # Catalyst Serverless Functions
│   ├── pdf_exporter/            # PDF report rendering microservice (Node18 / PDFKit)
│   └── analytics_builder/       # Trend analytics SQL aggregation worker (Node18 / MySQL2)
│
├── docs/
│   └── support_documents/
│       ├── Docs.md              # Full technical documentation
│       ├── DESIGN.md            # Frontend design spec
│       └── DEPLOYMENT.md        # Deployment reference
│
├── backend/
│   ├── main.py                  # FastAPI app, startup lifespan, internal triggers
│   ├── auth/
│   │   ├── simple_auth.py       # JWT auth & verification
│   │   ├── login_rate_limiter.py# Composite IP+Badge limiter & Catalyst Cache tracking
│   │   ├── captcha_verifier.py  # Google reCAPTCHA siteverify integration
│   │   └── role_guard.py        # RBAC + station scoping + audit logging
│   ├── db/
│   │   ├── connection.py        # MySQL connection pool
│   │   ├── cache_client.py      # Automatic 3-Segment Catalyst Cache router
│   │   ├── nosql_client.py      # Catalyst NoSQL client
│   │   └── schema_catalog.py    # Table metadata & schema builder
│   ├── llm/
│   │   ├── client.py            # QuickML LLM client
│   │   ├── native_toon/         # C++20 SIMD TOON encoder module
│   │   ├── sql_generator.py     # SQL generation with self-correction loop
│   │   ├── answer_formatter.py  # Answer formatting & intent router
│   │   └── prompts.py           # System prompts & prompt builders
│   ├── pipeline/
│   │   ├── query_pipeline.py    # Core query orchestrator
│   │   ├── station_scope/       # C++20 AST station security boundary engine
│   │   ├── media_resolver.py    # Stratus evidence media lookup
│   │   ├── trend_analytics.py   # Cache-accelerated trend analytics
│   │   └── rate_limiter.py      # Station daily AI token rate limiter
│   ├── routers/
│   │   ├── chat.py              # /api/chat, /api/chat/stream
│   │   ├── auth.py              # /api/auth/login, /api/auth/logout
│   │   ├── export.py            # Serverless PDF delegation
│   │   ├── analytics.py         # Trend analytics endpoints
│   │   ├── reports.py           # Document report analysis
│   │   └── voice.py             # Zia STT / TTS / Translate routes
│
└── frontend/
    ├── src/
    │   ├── api/ (auth.js, chat.js, analytics.js, reports.js, ...)
    │   ├── components/ (LoginPage, ChatWindow, AnalyticsDashboard, ...)
    │   └── hooks/ (useAuth.js)
```

---

## Environment Variables Configuration (`.env`)

| Variable | Description |
| :--- | :--- |
| **`CATALYST_API_TOKEN`** | Zoho OAuth access token |
| **`CATALYST_CLIENT_ID`** | Zoho OAuth Client ID for automatic token refresh |
| **`CATALYST_CLIENT_SECRET`** | Zoho OAuth Client Secret |
| **`CATALYST_REFRESH_TOKEN`** | Zoho OAuth Refresh Token (transparent refresh margin ~55 mins) |
| **`CATALYST_ORG_ID`** | Catalyst organization ID (`60074122671`) |
| **`DB_HOST`** | AWS RDS MySQL endpoint |
| **`NOSQL_KNOWLEDGE_TABLE`** | Zoho Catalyst NoSQL table ID for AI Knowledge Documents (`knowledge_documents`) |
| **`NOSQL_SESSIONS_TABLE`** | Zoho Catalyst NoSQL table ID for Session Metadata |
| **`NOSQL_TRANSCRIPTS_TABLE`**| Zoho Catalyst NoSQL table ID for Chat Transcripts |
| **`STRICT_DEVELOPMENT_MODE`** | `true` in CI/dev to re-raise primary path failures and eliminate fallback masking |
| **`CACHE_BASE_URL`** | Catalyst Cache BaaS endpoint |
| **`CACHE_SEGMENT_SECURITY`** | Cache Segment ID for failed login attempts & CAPTCHA states |
| **`CACHE_SEGMENT_AI_LIMITS`** | Cache Segment ID for station daily AI token budgets & keep-warm locks |
| **`CACHE_SEGMENT_PRECOMPUTE`** | Cache Segment ID for pre-computed Analytics & Ticker payloads |
| **`RECAPTCHA_SITE_KEY`** | Google reCAPTCHA site key (`6Ld3m24tAAAAAGwFxVJF8nU_x9TLboC9ORznIafo`) |
| **`RECAPTCHA_SECRET_KEY`** | Google reCAPTCHA secret key |
| **`CATALYST_PDF_FUNCTION_URL`**| Live URL of `pdf_exporter` serverless function |

---

## Running the Application Locally

You can run the full application locally using Docker Compose, which boots both the frontend and backend services:

```bash
docker compose up
```

- **Backend Gateway** runs on `http://localhost:8000` (FastAPI with reload enabled).
- **Frontend Web App** runs on `http://localhost:5173` (Vite dev server).

For manual execution (without Docker):

1. **Backend**:
   ```bash
   cd backend
   pip install -r requirements.txt
   uvicorn main:app --host 0.0.0.0 --port 8000 --reload
   ```
2. **Frontend**:
   ```bash
   cd frontend
   npm install
   npm run dev
   ```

---

## Database Schema Creation & Setup

To initialize the database tables on your configured MySQL database (like the AWS RDS MySQL instance configured in your `.env` file):

1. Make sure your `.env` has the correct `DB_HOST`, `DB_PORT`, `DB_NAME`, `DB_USER`, and `DB_PASSWORD` set.
2. Run the database setup script to create the schema:
   ```bash
   python backend/tools/setup_db.py
   ```
3. To create the tables and seed them with default/demo data:
   ```bash
   python backend/tools/setup_db.py --seed
   ```

---

## License

Copyright (C) 2024-2026 adarsh.v.h <adarshvh2005@gmail.com>

Licensed under the **GNU Affero General Public License v3.0** — see [LICENSE](LICENSE).
