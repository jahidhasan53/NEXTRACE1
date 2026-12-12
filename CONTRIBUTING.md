# Contributing to NEXTRACE

Welcome! **NEXTRACE** is open for community improvements, API enhancements, and security updates.

## Security & Ethical Boundaries

All contributions must strictly preserve NEXTRACE's consent-based principles:

- **Explicit Consent**: Camera and GPS permission APIs must enforce `consent_given=true` and `user_initiated=true`.
- **No Covert Collection**: Never add background camera capture, silent location tracking, phishing templates, or credential harvesting.
- **No Hardcoded Secrets**: Always use environment variables or runtime secret generation.

## How to Contribute

1. **Fork** this repository on GitHub and clone your fork:
   ```bash
   git clone https://github.com/jahidhasan53/NEXTRACE1.git
   cd NEXTRACE1
   ```
2. **Create a feature branch**:
   ```bash
   git checkout -b feat/your-improvement
   ```
3. **Run Backend Tests**:
   ```bash
   cd backend
   python3 -m pytest -v
   ```
4. **Commit & Push** and open a Pull Request against `main`.
