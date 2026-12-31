# Secure Smart Parking System (Group 2)

**Course:** IIB20804 IoT Application Security (Semester October 2026)  
**Institution:** Universiti Kuala Lumpur (UniKL MIIT)  
**Lecturer:** Noor Hazlina Abdul Mutalib  

## Project Overview
A two-slot IoT Smart Parking prototype using an **ESP32** with two **HC-SR04** ultrasonic sensors and Red/Green LEDs, secured end-to-end across **Mosquitto MQTT (mTLS)**, **Node-RED**, **Mobius 3.0.1 oneM2M (SQLite + internal mTLS)**, and a **Flask SOC Dashboard** aligned with the **MCMC MTSFB IoT SSP Management** framework.

## Architecture
- **Device Layer:** ESP32 (`ESP32_PARK_01`), 2× HC-SR04 sensors, 2× Red/Green LEDs, unique 2048-bit RSA X.509 certificate, NTP UTC time sync.
- **Network Layer:** Mosquitto MQTT broker over mutual TLS on TCP port `8883` (port `1883` disabled), per-client topic ACLs, scoped Windows Firewall rule (`FiParking8883`).
- **Service & Application Support Layer:** Authenticated Node-RED (`127.0.0.1:1881`), CSE mTLS edge gateway (`127.0.0.1:8443`) enforcing certificate-to-originator binding, and local Mobius IN-CSE (`127.0.0.1:7580`) with oneM2M ACP (`FiAELock01`, `FiDataLock01`).
- **Application Layer:** Flask SOC Dashboard (`127.0.0.1:5001`) with RBAC (`fi_admin` / `fi_view`), statistical `Z_ANOMALY` and `STALE`/`OFFLINE` alerting, and SQLite audit logging.

## Implemented Mandatory Security Controls (M1–M12)
- **M1:** Unique 2048-bit X.509 certificates for 12 device/service roles (`fi.cmd inventory`)
- **M2:** Mutual TLS on port `8883` (TLSv1.2 ESP32 / TLSv1.3 local); plaintext `1883` disabled
- **M3:** Least-privilege MQTT topic ACLs (`PUBACK 135` on unauthorised publish)
- **M4:** Ed25519 signed dashboard configuration updates with rollback protection
- **M5:** Loopback binding (`127.0.0.1`) and scoped inbound firewall rule `FiParking8883`
- **M6:** Dashboard RBAC (`fi_view` read-only vs `fi_admin` alert resolution with audit log)
- **M7:** oneM2M ACP policies (`HTTP 403 / RSC 4103` on unauthorised access)
- **M8:** mTLS to CSE edge (`8443`) and internal Mobius (`7580`) with certificate-to-originator binding
- **M9:** DFD, 12 STRIDE threats, MTSFB risk register, and attack tree
- **M10:** Multi-layer SOC alerting (`MQTT_TLS_ERROR`, `MQTT_ACL_DENIED`, `ACP_DENIED_4103`, `Z_ANOMALY`, `STALE`, `CONFIG_REFUSED`) with TTD < 2 s
- **M11:** Rehearsed compromised-device CRL revocation (`revoked.pem`) and recovery drill
- **M12:** Data minimisation (no personal driver data) and 24 h / 7-day retention rules

## Repository Structure
- `Arduino/ParkingSecure.ino` — ESP32 firmware (requires locally generated `Private.h`, excluded from Git)
- `Dashboard/` — Flask SOC dashboard (`app.py` and HTML templates)
- `NodeRED/flow.json` — Authenticated Node-RED telemetry validation and Mobius forwarding flow
- `Database/Schema_Fi.sql` — Database schema reference
- `cse.py`, `LabTLS.js`, `lab.py`, `fi.py`, `runtime.py`, `validation.py`, `evidence.py`, `verify_local.py` — Local testbed, mTLS edge, PKI, validation, and verification scripts
- `pasang.cmd`, `semak.cmd`, `sambung.cmd`, `fi.cmd` — Windows setup, service check, startup, and CLI helpers
- `configs/` — Sanitised configuration files (`mosquitto.conf`, `acl.txt`, `policy.json`)
- `evidence/` — Exported CSV verification logs (`Alerts.csv`, `Events.csv`, `Parking.csv`, `Sijil.csv`)

## Quick Setup & Verification (Windows Testbed)
1. Install Python dependencies: `pasang.cmd`
2. Check baseline services: `semak.cmd`
3. Generate local PKI, credentials, and `Private.h` outside the repo (`%USERPROFILE%\FiParkingPrivateV2`): `fi.cmd setup`
4. Run offline validation tests: `fi.cmd selftest`
5. Start all secured services: `sambung.cmd`
6. Run security verification tests:
   - `fi.cmd check` / `fi.cmd no-cert` (mTLS verification)
   - `fi.cmd acl` (MQTT ACL denial — `PUBACK 135`)
   - `fi.cmd denied` / `fi.cmd latest` (oneM2M ACP — `403 RSC 4103` vs `200 RSC 2000`)
   - `fi.cmd sign 2 15` → `fi.cmd apply 2` → `fi.cmd tamper-test` → `fi.cmd apply 1` (signed config & rollback test)
   - `fi.cmd revoke` → `fi.cmd renew` (incident response drill)
   - `fi.cmd retention` / `fi.cmd evidence` (retention audit & CSV export)

## Security & Secrets Notice
All private keys, certificates, `Private.h`, CA passphrases, and local SQLite databases are generated outside this repository in `%USERPROFILE%\FiParkingPrivateV2` and excluded via `.gitignore`. No secrets are committed to this repository.
