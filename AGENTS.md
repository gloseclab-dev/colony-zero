# Repository guidance

- Keep COLONY ZERO local-first. Bind services to loopback by default and make mock mode the default.
- Runtime agents must not receive shell, arbitrary filesystem, or unrestricted network tools.
- Use only bundled or explicitly selected synthetic defensive cybersecurity datasets in tests and demos.
- Keep agent lifecycle changes validated, task execution bounded, and all messages/events auditable and persistent.
- Preserve the existing frontend visual identity. Do not build the full 3D environment before its planned milestone.
- Pin direct and transitive Python dependencies in `requirements.lock`; keep the npm lockfile in sync with `frontend/package.json`.
- Backend development port is 8000; frontend development port is 5173. Use `npm.cmd` in Windows PowerShell instructions.
- Run `python -m pytest` and the frontend production build after changes. Do not begin a later milestone without explicit approval.
