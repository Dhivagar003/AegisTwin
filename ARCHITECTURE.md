# Architecture and operations

## Data flow

The desktop launcher starts a single FastAPI process and independent collector threads. sensors.py reads authorized local data. engine.py normalizes records, writes to SQLite in WAL mode and evaluates rules. twin.py manages the dependency graph, risk and recovery approvals. identity.py handles roles, sessions and MFA. The dashboard uses local HTML, CSS, JavaScript and SVG, polls every five seconds and never requires a CDN. The two map modes are a layered graph and a rotatable orthographic projection with depth based on asset type.

Practice, live and imported records use distinct workspace keys. New observed hosts become graph nodes until 60 assets are present. Owners must add service relationships and financial rates. Asset names are case sensitive. A recently observed host can reappear after a restore. A heartbeat shows a collector is running, not that business services are healthy.

## Inputs and rules

Use `python start.py --help` inside the virtual environment. Only collect data on systems you are authorized to monitor.

| Flag | Source | Interpretation |
| --- | --- | --- |
| default | Host metadata and new non-loopback IPv4 TCP connections | Every 60 and 3 seconds. Short connections can be missed |
| --windows | Local Security events 4624 and 4625 | Last six minutes, maximum 1,000 events per poll, deduplicated, checked every eight seconds |
| --ssh PATH | OpenSSH auth.log | Parses common Failed and Accepted lines |
| --firewall PATH | UFW BLOCK log | Four distinct denied ports in five minutes for the same source and destination |
| --suricata PATH | EVE JSON alert lines | Creates incident based on signature severity |
| --watch FOLDER | Sizes and modification times | Nonrecursive, 5,000 files maximum. Ten changed entries in a five-second interval raise a review case |
| --nids PATH | JSON Lines file | One prediction per complete line. Anomaly creates a medium incident |
| --ollama qwen3.5:4b | Existing local Ollama on port 11434 | Optional case review. Sends rule title, severity, technique, event sources, types and time offsets |

File followers begin at EOF. Malformed lines are skipped. Events use collection time except Windows records. No guaranteed replay after interruption or rotation. File bursts have legitimate causes and cannot diagnose ransomware. Use Sources to import examples/review.eml or examples/prediction.json. Mail review compares sender, Reply-To and external link domains without visiting links or scanning attachments.

Five login failures in 300 seconds for the same source, host, user and IP create a Medium case. A subsequent success within the window creates a separate High case and resets the sequence. The most recent 50 failures can be included. ATT&CK tags are hypotheses. Open cases add 40, 18 or 7 points for High, Medium and Low, capped at 100. Each consumer inherits half the highest upstream score if greater than its own score. This ranking is not a probability. A zero indicates no scored cases. Mail cases without a matching node remain in the case queue.

## Optional machine learning

Install `python -m pip install -r requirements-ml.txt`. The Isolation Forest model uses total events, failure counts, distinct IP field values and file bursts per minute. It requires 30 active minutes in a three-hour history, separate from the last completed minute it evaluates. It produces advisory labels only.

Train a separate Random Forest with a labeled CSV using `python train_nids.py Train_data.csv --target class --output model`. Expected labels are normal and anomaly. The script splits 80/20, fits a categorical encoder on training rows and writes model/nids.joblib and model/metrics.json with a confusion matrix and classification report. No user dataset or fitted model is bundled. Never load untrusted serialized models.

For an existing prediction service create an empty predictions.jsonl first and launch AegisTwin with `--nids predictions.jsonl`. From the producer use the same absolute output path:

```python
from train_nids import append_result
append_result(output_path, destination_host, source_ip, predicted_label, probability)
```

Use actual flow metadata. Confidence is a fraction from 0 to 1. Supply a valid IP and a host matching the asset name. The reader consumes predictions. It does not perform live packet feature extraction. Your existing model and local Ollama server have not been connected or altered.

## Security and limits

Run only on a trusted workstation. No external deployment, automated host containment, real service restoration, VM cloning or cloud scanning. The launcher defaults to 127.0.0.1. Do not enable container mode on a native machine. Database contents include salted scrypt password hashes, authenticator seeds and private telemetry. The application does not encrypt SQLite. Protect the OS profile and stop the application before private backups. Storage has no automatic retention policy. Never publish private logs, reports, keys or databases.

The SHA-256 chain covers selected administrative and case actions. Save its head independently to detect truncation. A privileged database writer could rewrite the whole ledger. Recovery checks the recorded snapshot hash, audit links, different approver and post-restore configuration. Snapshot restore never writes to monitored hosts. PDF uses Latin-1 for body text. Keep JSON for international names and notes.

## Validation

The bundled test suite exercises authentication, replay checks, access boundaries, dependency cycle rejection, impact math, approvals, tamper detection, collector fixtures, the file-to-incident path and PDF output. Windows and TCP parsing use fixtures. Browser rendering and physical Windows execution require local checks. The optional training pipeline was smoke-tested with fabricated data. No real-world accuracy claim is made.

## Technical references

[Windows Get-WinEvent](https://learn.microsoft.com/en-us/powershell/module/microsoft.powershell.diagnostics/get-winevent) · [Suricata EVE](https://docs.suricata.io/en/latest/output/eve/eve-json-output.html) · [RFC 6238](https://www.rfc-editor.org/rfc/rfc6238) · [OWASP password storage](https://cheatsheetseries.owasp.org/cheatsheets/Password_Storage_Cheat_Sheet.html) · [Ollama generate API](https://docs.ollama.com/api/generate)
