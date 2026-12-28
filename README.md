# AegisTwin
### Cybersecurity monitoring, dependency analysis and recovery decisions

AegisTwin connects local telemetry to a service dependency graph. Hostnames observed in sensor records become asset nodes. People supply dependencies, restart times and business costs. This is a logical model of infrastructure for a trusted lab machine.

## Windows quick start

1. Extract the complete ZIP into a writable folder. Use Python 3.12, preferably 64-bit. Check with `py -3 --version`.
2. Double-click **Launch-Windows.bat**. Keep the terminal open. The first run creates a local .venv and downloads Python packages from PyPI. No npm, external database or Docker is required.
3. Open **http://127.0.0.1:8765** if the browser does not open automatically. Create an administrator using a name like dhivagar, a unique password of at least 12 characters and the private first-run code printed in the terminal. Do not share this code.
4. The dashboard starts in **Practice lab**. Select **Live sensors** at the top right, then **Events**. Look for a Host heartbeat showing OS and disk space at startup and every minute. Open **Sources** to check sensor status.
5. Stop with Ctrl+C. Restart using the same launcher. Data persists in .aegistwin under your home folder. With storage blocked, sign-in stays in memory and a refresh requires another sign-in. The saved account and data remain on disk. Sessions expire after eight hours or a server restart.

If Windows Security log access fails, leave security policies unchanged. Run `.venv\Scripts\python.exe check_sources.py` from the extracted directory. Start with `.venv\Scripts\python.exe start.py` for host and TCP monitoring only. A red Windows badge does not prevent the other collectors from running. Use `Launch-Windows.bat --port 8770` in Command Prompt if port 8765 is busy.

### Manual installation in Windows Command Prompt

```bat
py -3.12 -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
.venv\Scripts\python.exe start.py --windows
```

### Linux

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements.txt
python start.py
```

## Interview demonstration

**Explore the graph.** Practice lab starts with eight assets, 26 synthetic events and five cases. Select Identity and follow the arrows to Order API, Payroll and ops-01. Select 3D view and rotate the projection. Use the flat view for overlapping nodes.

**Compare two decisions.** In Scenarios select Identity, a 60-minute outage and a 10-minute failover. Baseline loss is ₹40,000. Alternate loss is ₹13,333.33. Estimated savings are ₹26,666.67. These calculations use fictional costs and never disconnect real machines.

| Service | Rate | Baseline downtime | Failover downtime |
| --- | ---: | ---: | ---: |
| Payroll | ₹8,000/h | 75 min | 25 min |
| Storefront | ₹24,000/h | 75 min | 25 min |

The root outage is supplied directly. Each dependent asset waits for its last affected provider to return, then adds its own restart time. FIN-07 returns five minutes after Payroll. Charge distinct business services only to avoid double counting. Edit rates in Twin, then rerun.

**Investigate a case.** Search for maya in Events. The email arrived after the first login failure. That timing cannot establish a compromise. In Incidents open Login after repeated failures. Inspect the six records. Assign Tier 2, select Escalated and save a decision requesting owner and MFA verification. Export the saved PDF or evidence JSON. Escalations remain local.

**Demonstrate recovery.** Create a second L2 account from Settings. As Admin capture a snapshot from Recovery, then change Payroll's hourly rate in Twin. Sign out. As L2 request a restore of that snapshot and enter a reason. Sign back in as Admin and approve it. Check Payroll's restored rate, the automatic pre-restore backup and Audit. Use separate people for genuine separation of duties. Only the twin asset configuration changes. No Windows files, incidents or real services are restored.

**Verify monitoring.** Select Live sensors and check for a heartbeat. For a safe live file test, stop the app and run `Launch-Windows.bat --watch "C:\path\to\your\test-folder"` with an existing folder you own. Add one harmless document there and wait up to ten seconds. Look for a Files event. Avoid watching application or database directories.

## Accounts

| Role | Permissions |
| --- | --- |
| L1 | Read evidence, import, investigate, escalate and run comparisons |
| L2 | L1 plus case closure, asset editing, snapshots, restore requests and audit review |
| Admin | L2 plus accounts and approval of another user's restore request |
| Auditor | Read-only investigation, reports, comparisons and audit |

Settings supports optional six-digit time-based MFA. Keep a secure backup of the setup key before enrollment. Wait for a fresh code after confirming. No automated MFA or password recovery is included. Maintain a second admin for account continuity.

## Tests and Docker

After activating the virtual environment run `python -m pip install -r requirements-test.txt` then `python -m unittest -v`. Tests use temporary databases and synthetic fixtures.

Optional `docker compose up --build` creates a separate practice workspace on localhost with a named volume. Read the first-run code from the container logs. Native host sensors are disabled inside this container. Use the native launcher for Windows monitoring. Never publish outside loopback.

See ARCHITECTURE.md for ML, Ollama, input formats, risk scoring, threat assumptions and limits.
