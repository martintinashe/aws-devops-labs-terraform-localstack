#!/usr/bin/env bash
set -e
sudo mkdir -p /opt/secod
sudo cp -r ./* /opt/secod/
sudo chown -R pi:pi /opt/secod
chmod +x /opt/secod/run_secod.sh
sudo apt-get update && sudo apt-get install -y python3-opencv python3-boto3 python3-numpy python3-qrcode
sudo cp /opt/secod/secod.service /etc/systemd/system/secod.service
sudo systemctl daemon-reload
sudo systemctl enable --now secod.service
echo "SecOD Edge Appliance installed and running via systemd!"
