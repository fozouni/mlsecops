#!/usr/bin/env bash
# Installs Docker Engine + Compose plugin on Ubuntu.
# Run with:  bash install-docker.sh
set -euo pipefail

# 1. Make the hostname resolve (only added if it is not there already)
if ! grep -qw "server-2-public" /etc/hosts; then
  echo "127.0.0.1 server-2-public" | sudo tee -a /etc/hosts
fi

# 2. Prerequisites and Docker's official GPG key
sudo apt-get update
sudo apt-get install -y ca-certificates curl
sudo install -m 0755 -d /etc/apt/keyrings
sudo curl -fsSL https://download.docker.com/linux/ubuntu/gpg -o /etc/apt/keyrings/docker.asc
sudo chmod a+r /etc/apt/keyrings/docker.asc

# 3. Add Docker's apt repository
sudo tee /etc/apt/sources.list.d/docker.sources > /dev/null <<EOF
Types: deb
URIs: https://download.docker.com/linux/ubuntu
Suites: $(. /etc/os-release && echo "${UBUNTU_CODENAME:-$VERSION_CODENAME}")
Components: stable
Architectures: $(dpkg --print-architecture)
Signed-By: /etc/apt/keyrings/docker.asc
EOF

# 4. Install Docker
sudo apt-get update
sudo apt-get install -y docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin

# 5. Start Docker now and on every boot, then show its status
sudo systemctl enable --now docker


mkdir -p /etc/docker
echo '{"registry-mirrors": ["https://docker.arvancloud.ir","https://docker.iranserver.com"]}' | sudo tee /etc/docker/daemon.json > /dev/null
sudo systemctl daemon-reload && sudo systemctl restart docker

sudo systemctl status docker --no-pager

sudo chmod 600 acme/acme.json

echo "permission for acme.json changed 😎"

echo "Everything is READY 🚀🚀🚀"
