# Contributing to NEXTRACE

Welcome! **NEXTRACE** is open for community improvements, security enhancements, and feature updates.

## Security & Ethical Boundaries

All contributions must strictly preserve NEXTRACE's consent-based principles:

- **Explicit Browser Consent**: Camera (`MediaDevices`) and GPS (`Geolocation`) features must always require an explicit user click and consent confirmation.
- **No Covert Collection**: Never add background camera capture, silent location tracking, phishing templates, or credential harvesting.
- **No Hardcoded Secrets**: Always use environment variables or runtime secret generation.

## How to Contribute

1. **Fork** this repository on GitHub and clone your fork:
   ```bash
   git clone https://github.com/<your-username>/NEXTRACE.git
   cd NEXTRACE
   ```
2. **Create a feature branch**:
   ```bash
   git checkout -b feat/your-improvement
   ```
3. **Install & Test**:
   - Backend tests:
     ```bash
     cd backend
     python3 -m pytest -v
     ```
   - Frontend build check:
     ```bash
     cd frontend
     npm install && npm run build
     ```
4. **Commit & Push**:
   ```bash
   git add .
   git commit -m "feat: describe your change"
   git push origin feat/your-improvement
   ```
5. Open a **Pull Request** against `main` describing what changed and test results.

