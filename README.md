# SchemeMate AI

### Find the support your business may be eligible for.

SchemeMate AI helps entrepreneurs discover government schemes, understand eligibility, and plan the next steps. Create a profile, explore relevant programs, and get clear explanations about what may fit and what requirements are still missing.

<p align="center">
  <a href="https://scheme-mate-ai-1.onrender.com/"><strong>Open the live app &rarr;</strong></a>
  &nbsp;&nbsp;&middot;&nbsp;&nbsp;
  <a href="https://scheme-mate-ai-1.onrender.com/docs">API documentation</a>
  &nbsp;&nbsp;&middot;&nbsp;&nbsp;
  <a href="https://scheme-mate-ai-1.onrender.com/health">Service health</a>
</p>

<p align="center">
  <img alt="Python" src="https://img.shields.io/badge/Python-3.12-3776AB?logo=python&logoColor=white">
  <img alt="FastAPI" src="https://img.shields.io/badge/API-FastAPI-009688?logo=fastapi&logoColor=white">
  <img alt="Flutter" src="https://img.shields.io/badge/App-Flutter-02569B?logo=flutter&logoColor=white">
</p>

---

## What you can do

| Discover | Understand | Take action |
| --- | --- | --- |
| Browse and search government support schemes | See eligibility outcomes and the reasons behind them | Follow a personalized action plan and official application links |
| Match schemes to your business profile and goals | Review missing requirements and documents | Scan documents to help fill in profile details |
| Use the app in English, Tamil, or Hindi | Ask the in-app assistant for guidance | Find nearby support partners and use financial tools |

SchemeMate combines rule-based eligibility checks with AI-assisted relevance ranking. Eligibility rules remain explicit, so results can explain why a scheme appears to match or which condition needs attention. Document scans are presented for user review.

## A simple journey

```text
Build a business profile
          |
          v
Explore potentially relevant schemes
          |
          v
Review eligibility and missing requirements
          |
          v
Prepare documents and follow the action plan
          |
          v
Continue through the official scheme portal
```

> SchemeMate provides discovery and preparation support. Always confirm current rules and submit applications through the official government channel.

## Built for access

- **Multilingual:** English, Tamil, and Hindi interface translations.
- **Mobile-first:** Flutter app with web support, voice features, and local caching.
- **Explainable matching:** Deterministic eligibility checks paired with relevance ranking.
- **Document assistance:** OCR can extract details for the user to review before updating a profile.
- **Security-minded:** Authentication, role-based access, request rate limits, security headers, and protections around AI input and output.

## Technology

| Layer | Tools |
| --- | --- |
| Client | Flutter and Dart |
| API | Python, FastAPI, SQLAlchemy |
| Data | PostgreSQL (including Supabase) or SQLite for local development |
| Matching | Eligibility rules, semantic ranking, and AI services |
| Documents | OCR-based text extraction |
| Hosting | Render |

## Repository map

```text
.
|-- backend/                 # FastAPI service, API routes, models, and tests
|-- mobile/flutter_app/      # Flutter application for web and mobile
|-- data/                    # Scheme and eligibility seed data
|-- infrastructure/          # Monitoring configuration
|-- scripts/                 # Build and deployment helpers
|-- render.yaml              # Render Blueprint configuration
`-- README.md
```

## Run locally

### API

Requires Python 3.12 or a compatible Python version supported by the dependencies.

```bash
cd backend
python -m venv .venv
```

Activate the environment, then install and run:

```bash
pip install -r requirements.txt
python -m uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
```

The API uses SQLite by default for local development. To use PostgreSQL, configure `DATABASE_URL` in `backend/.env` using the template in `backend/.env.example`. Configure valid JWT secrets for authentication features.

- API: `http://localhost:8000`
- Interactive API docs: `http://localhost:8000/docs`
- Health check: `http://localhost:8000/health`

### Flutter app

Requires the Flutter SDK.

```bash
cd mobile/flutter_app
flutter pub get
flutter run
```

## Deployment

The root `render.yaml` defines the Render service. Its build script installs Flutter, builds the Flutter web client, and places the web assets in the FastAPI static directory. The service then serves the client and API from the same origin.

For a new deployment, configure the environment values marked `sync: false` in Render, including the database connection and email delivery credentials if those features are needed. Keep secrets in the hosting provider's environment settings, never in source control. See `render.yaml` and `backend/.env.example` for the configuration names.

## Contributing

Issues and pull requests are welcome. Please describe the change, include steps to reproduce or review it, and avoid committing credentials or user data.

---

<p align="center">
  <strong>SchemeMate AI</strong><br>
  Making scheme discovery easier to understand and act on.
</p>
