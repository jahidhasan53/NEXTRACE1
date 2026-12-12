# NEXTRACE Local Development Setup (Windows / VS Code)

## Prerequisites

- Python 3.11+
- Node.js 20+ and npm
- PostgreSQL 15+
- Git & VS Code

## Backend Setup

1. Navigate to `backend/`:
   ```powershell
   cd NEXTRACE\backend
   ```
2. Create and activate a Python virtual environment:
   ```powershell
   python -m venv .venv
   .\.venv\Scripts\Activate.ps1
   ```
3. Copy `.env.example` to `.env` and fill in your local PostgreSQL credentials and `SECRET_KEY`.
4. Install dependencies when ready to begin backend development:
   ```powershell
   pip install -r requirements.txt
   ```
5. Start the development API server:
   ```powershell
   uvicorn app.main:app --reload
   ```

## Frontend Setup

1. Navigate to `frontend/`:
   ```powershell
   cd NEXTRACE\frontend
   ```
2. Copy `.env.example` to `.env` if custom overrides are needed.
3. Install dependencies when ready to begin frontend development:
   ```powershell
   npm install
   ```
4. Start the Vite dev server:
   ```powershell
   npm run dev
   ```

