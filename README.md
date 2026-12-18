# COLONY ZERO

<p align="center">
  <img src="docs/branding/mark.svg" width="80" height="80" alt="COLONY ZERO orbital mark">
</p>

![COLONY ZERO — Intelligence, visualized](docs/colony-zero-banner.svg)

**Intelligence, visualized.** A local-first, experimental multi-agent cybersecurity research laboratory. Five specialized agents collaborate on bundled fictional defensive evidence, with auditable missions, governed memory and an optional interactive 3D world.

![Overview of the experimental laboratory](artifacts/milestone-06/overview.jpg)

*Actual production-preview capture of the experimental laboratory. Runtime shown in mock mode.*

### Explore the interface

| Mission Control | Agent Center |
| --- | --- |
| [![Mission Control showing a completed synthetic review](artifacts/branding/mission-control.jpg)](artifacts/branding/mission-control.jpg) | [![Agent Center showing the registered roster](artifacts/branding/agent-center.jpg)](artifacts/branding/agent-center.jpg) |
| Collective Intelligence Hub | Mission Replay |
| [![Holographic hub in the experimental laboratory](artifacts/milestone-06/hub-presentation.jpg)](artifacts/milestone-06/hub-presentation.jpg) | [![Historical replay controls in the laboratory](artifacts/branding/mission-replay.jpg)](artifacts/branding/mission-replay.jpg) |

These are application captures from mock runtime sessions. See the [60-second demo guide](docs/DEMO.md) for a walkthrough.

## Project status

**Experimental prototype · Release approval pending.** Mock mode is the safe default. The Milestone 05 database incident remains OPEN. The owner accepted its documented residual risk for isolated alpha preparation. Local API authorization has a full-operator bearer trust boundary. Formal Milestone 06 sustained performance acceptance remains **NO-GO**. The optional 3D experience is experimental and carries no target-hardware performance guarantee.

## What makes it different

- **Evidence-grounded missions** — validated structured outputs, synthetic evidence references and persistent agent messages.
- **Governed memory** — private and approved collective records, provenance, review and revocation, and bounded contextual retrieval.
- **Live control surface** — mission history, lifecycle states, communication feed, event timeline and memory inspection synchronized through one WebSocket.
- **Spatial interface** — a lazy-loaded laboratory with selectable rooms and agents, camera presets, optional character movement, a collective hub and read-only mission replay.
- **Provider choice** — deterministic Mock by default, loopback Ollama, or explicitly authorized Groq and Gemini. No automatic provider fallback.

## The colony

| Agent | Responsibility |
| --- | --- |
| ARCHITECT | Orchestrates missions and produces the final validated synthesis. |
| SENTINEL | Examines fictional security telemetry and separates observations from hypotheses. |
| ANALYST | Evaluates synthetic evidence and produces bounded defensive findings. |
| SPECTER | Reviews supplied fictional advisories and source references. |
| MNEMOS | Summarizes validated findings into provenance-linked memory. |

The orchestration and permission rules remain deterministic. Model outputs are informational and validated before application-controlled use.

## Virtual laboratory

The 3D LAB opens from the dashboard and shares its runtime state and WebSocket. Explore the five workstations and Collective Intelligence Hub, switch camera shots and graphics presets, or return to the 2D dashboard. Character, movement and communication overlays are optional. LOW is the default graphics preset.

![Collective Intelligence Hub](artifacts/milestone-06/hub-presentation.jpg)

The hub visualizes available runtime information. Live messages and recorded replay are distinguished; replay reads persisted events and never reruns inference. Missing historical state remains unknown.

## Collective memory

Agent-owned memories retain evidence links, source missions, confidence and uncertainty when available. Collective publication requires explicit review. Governance supports quarantine, revocation and deletion; FTS5 search and context construction enforce scope and eligibility. Historical context is untrusted data and cannot grant permissions or become current mission evidence. Cloud memory disclosure requires separate opt-in for private and collective memory.

## Architecture

```mermaid
flowchart TD
    UI["React dashboard and optional 3D lab"]
    API["FastAPI REST and WebSocket"]
    RT["Bounded agent runtime"]
    GW["Shared LLM gateway"]
    DB["SQLite events, missions and memory"]
    MOCK["Deterministic mock"]
    OLL["Local Ollama"]
    CLOUD["Opt-in Groq or Gemini"]
    UI <-->|REST and events| API
    API <--> RT
    RT <--> DB
    RT --> GW
    GW --> MOCK
    GW --> OLL
    GW --> CLOUD
```

## Technology

| Layer | Stack |
| --- | --- |
| Backend | Python 3.13, FastAPI, Pydantic, Uvicorn |
| Persistence | SQLite with FTS5 when available |
| Frontend | React, TypeScript, Vite |
| Spatial rendering | Three.js, React Three Fiber, Drei |
| Inference | Mock, Ollama, Groq, Google Gemini |
| Transport | REST and WebSocket |

## Local setup

Use Python 3.13, Node.js 20.19+ in the 20.x line or 22.12+, npm and Git. From the repository root on Windows:

```powershell
.\scripts\setup.ps1
$env:COLONY_OPERATOR_TOKEN = & .\.venv\Scripts\python.exe -c "import secrets; print(secrets.token_urlsafe(32))"
Set-Clipboard -Value $env:COLONY_OPERATOR_TOKEN
.\scripts\dev.ps1
```

On Linux or macOS:

```sh
sh scripts/setup.sh
export COLONY_OPERATOR_TOKEN="$(.venv/bin/python -c 'import secrets; print(secrets.token_urlsafe(32))')"
.venv/bin/python scripts/launch.py
```

Open [http://127.0.0.1:5173/](http://127.0.0.1:5173/) and unlock with the operator token. Clear the clipboard after pasting. Press Ctrl+C to stop the launcher-owned services. Mock mode and a unique temporary database protect existing runtime data. The database is retained after shutdown. See [installation](docs/INSTALLATION.md) and [troubleshooting](docs/TROUBLESHOOTING.md) for platform details and diagnostics. Linux and macOS remain unverified.

### Provider configuration

Mock requires no model or credentials. The convenience launcher always forces mock mode. For other providers, start the backend manually with a separate isolated database as described in [installation](docs/INSTALLATION.md). To use a running loopback Ollama server with the configured model already installed, set these variables in its launch session:

```powershell
$env:COLONY_MODE = 'ollama'
$env:COLONY_OLLAMA_BASE_URL = 'http://127.0.0.1:11434'
$env:COLONY_OLLAMA_MODEL = 'llama3:8b-instruct-q4_K_M'
```

Groq and Gemini send synthetic evidence to external services and may incur charges. Only opt in when authorized. In the backend launch session, configure the appropriate API key securely as `GROQ_API_KEY` or `GEMINI_API_KEY`, then select one provider:

```powershell
# Groq
$env:COLONY_MODE = 'groq'
$env:COLONY_LLM_LOCAL_ONLY = 'false'
$env:COLONY_GROQ_CLOUD_CONSENT = 'true'
```

```powershell
# Gemini
$env:COLONY_MODE = 'gemini'
$env:COLONY_LLM_LOCAL_ONLY = 'false'
$env:COLONY_GEMINI_CLOUD_CONSENT = 'true'
```

Models and budgets are configurable through the settings in `backend/colony_zero/settings.py`. Never put keys in frontend variables, source, logs or SQLite. Cloud memory disclosure remains off unless the separate private or collective consent setting is explicitly enabled. Restart the backend after changing settings.

## Security and privacy

Services bind to loopback by default, validate Host and Origin, and restrict CORS. Runtime agents have default-deny permissions and no shell, arbitrary filesystem or unrestricted network tools. Provider requests pass through the shared bounded gateway. Human governance actions require a high-entropy server-side reviewer token, which does **not** authenticate a Windows user.

API reads, controls and WebSockets require an operator bearer token. It grants full operator access and does not authenticate a Windows user. Do not expose the services publicly or use real sensitive datasets. See [release status](docs/RELEASE_STATUS.md) for the outstanding findings.

## Validation

From the repository root:

```powershell
.\.venv\Scripts\python.exe -m pytest
Set-Location frontend
npm.cmd test
npm.cmd run build
```

Run `python scripts/release_check.py --links` to check the release inventory and documentation. The [Windows and Ubuntu CI run](https://github.com/gloseclab-dev/colony-zero/actions/runs/50244310278) passed for `fff1d2f`. Later changes require fresh validation. Local results are recorded separately.

## Roadmap and limitations

- Retain the open Milestone 05 incident and review local API authorization before release.
- Establish reproducible clean-clone validation and release documentation.
- Validate sustained 3D performance on target hardware before formal acceptance.
- Continue experimental visual improvements after acceptance criteria are met.

The laboratory is a prototype. WebGL availability varies by browser and hardware, the 3D bundle is substantial, and provider access depends on credentials and service eligibility. The 2D dashboard remains available when 3D is unavailable. See [release status](docs/RELEASE_STATUS.md) and [known limitations](docs/KNOWN_LIMITATIONS.md).

## Contributing and license

The repository includes the [Apache License 2.0](LICENSE). See [contributing](CONTRIBUTING.md) and the [security policy](SECURITY.md). Keep credentials, databases and local diagnostics out of proposed changes. Public release has not been approved.
