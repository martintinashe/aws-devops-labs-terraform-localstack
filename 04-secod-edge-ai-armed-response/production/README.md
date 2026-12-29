# SecOD — Production Commercial Edge & Cloud Bundle

This directory contains the **commercial field-deployment release** of SecOD (`af-south-1`). Unlike the root Proof-of-Concept directory (which includes Galaxy S25 FE tunnel defaults and `sim_cam2.py` for lab demonstrations), this production bundle enforces:

1. **Mandatory Zero-Touch Onboarding (`/onboard` + `setup_wizard.py`):** On first boot without `/opt/secod/.env`, `run_secod.sh` automatically launches `setup_wizard.py` on port `8085`, printing an ASCII QR code in the boot console and serving an inline SVG QR code for mobile field setup.
2. **Real NVR RTSP Streams Only:** Requires `NVR_RTSP_CAM1` (and optional `NVR_RTSP_CAM2`) provisioned into `chmod 600 /opt/secod/.env` during onboarding—no local lab simulators or fallback IPs.
3. **Production `systemd` Appliance Service:** Installed to `/opt/secod` via `sudo ./install_pi.sh` and managed by `secod.service`.
