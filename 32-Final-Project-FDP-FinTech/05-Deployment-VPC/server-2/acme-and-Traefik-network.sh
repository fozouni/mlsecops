#!/bin/bash

# sudo apt-get update; sudo apt-get upgrade -y

# # curl -fsSL https://get.docker.com | sh

# sudo apt-get install -y docker-ce docker-ce-cli containerd.io docker-compose-plugin docker-ce-rootless-extras docker-buildx-plugin

# sudo systemctl daemon-reload

# sudo systemctl restart docker

sudo chmod 600 acme/acme.json

echo "permission for acme.json changed 😎"

sudo docker network create traefik

echo "Everything is READY 🚀🚀🚀"