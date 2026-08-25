# Employee Leave Management System (ELMS)

A Flask-based leave management platform that combines rule-based logic with local LLM reasoning to score and process employee leave requests, plus forecast future leave demand.


- **Hybrid Leave Scoring** — Leave requests are evaluated with a weighted 75/25 pipeline: 75% deterministic rule-based scoring, 25% LLM-based reasoning, producing a more nuanced approval recommendation than rules alone.
- **Local LLM Integration** — Uses [Ollama](https://ollama.com/) running the Qwen model for on-device inference, avoiding reliance on external LLM APIs.
- **SHA-256 Keyed TTL Caching** — Repeated/similar requests are cached using a SHA-256-keyed cache (256-entry cap, 120s TTL) to cut down on redundant LLM calls and speed up response times.
- **Leave Demand Forecasting** — Generates 30-day and 90-day forecasts of leave demand to support staffing and planning decisions.
- **Role-Based Access Control (RBAC)** — Approval workflows are gated by role, separating employee, manager, and admin permissions.
- **JWT Authentication** — Secure, stateless auth for API access.

## Tech Stack

| Layer          | Technology            |
|----------------|------------------------|
| Backend        | Python, Flask          |
| ORM            | SQLAlchemy             |
| Auth           | JWT                    |
| LLM Inference  | Ollama (Qwen)          |
| Caching        | In-memory SHA-256 keyed TTL cache |

## Architecture Overview

1. **Request Intake** — An employee submits a leave request through the API.
2. **Hybrid Scoring Pipeline** — The request is scored by:
   - A **rule engine** (75% weight) checking policy constraints (leave balance, notice period, team coverage, etc.)
   - An **LLM reasoning pass** (25% weight) via Ollama/Qwen, which factors in contextual nuance not easily captured by static rules
   - The two scores are combined into a final recommendation.
3. **Caching Layer** — Each scored request is hashed (SHA-256) and cached for 120 seconds (capped at 256 entries), so repeated or similar requests skip redundant LLM calls.
4. **Approval Workflow** — Requests route through an RBAC-gated approval chain based on the requester's role and the manager/admin hierarchy.
5. **Forecasting Module** — Historical leave data is aggregated into rolling 30-day and 90-day forecasts to flag upcoming demand spikes.

## Getting Started

### Prerequisites

- Python 3.9+
- [Ollama](https://ollama.com/) installed locally with the Qwen model pulled (`ollama pull qwen`)
- pip / virtualenv

### Installation

```bash
# Clone the repository
git clone https://github.com/<original-author-username>/elms.git
cd elms

# Create and activate a virtual environment
python -m venv venv
source venv/bin/activate  # On Windows: venv\Scripts\activate

# Install dependencies
pip install -r requirements.txt

# Set environment variables
export JWT_SECRET_KEY="your-secret-key"
export DATABASE_URL="sqlite:///elms.db"
export OLLAMA_HOST="http://localhost:11434"

# Run database migrations (if applicable)
flask db upgrade

# Start the app
flask run
```

### Usage

1. Register/authenticate to receive a JWT.
2. Submit a leave request via the API or UI.
3. The hybrid scoring pipeline evaluates the request and returns a recommendation.
4. Managers/admins review and approve/reject requests through the RBAC-protected approval endpoints.
5. View demand forecasts via the forecasting endpoint/dashboard.

