#!/usr/bin/env bash
# Instala o NVIDIA Container Toolkit no Ubuntu/Debian e configura o Docker do host.
# REINICIA o Docker e interrompe temporariamente os outros containers da máquina.
# Execute apenas após revisar: sudo bash scripts/setup-nvidia-container-toolkit.sh
set -euo pipefail

if [[ ${EUID} -ne 0 ]]; then
  printf '%s\n' 'Execute este script com sudo.' >&2
  exit 1
fi

export DEBIAN_FRONTEND=noninteractive
apt-get update
apt-get install -y --no-install-recommends ca-certificates curl gnupg

workdir=$(mktemp -d)
trap 'rm -rf -- "$workdir"' EXIT
curl -fsSL https://nvidia.github.io/libnvidia-container/gpgkey -o "$workdir/nvidia.key"
gpg --dearmor -o "$workdir/nvidia.gpg" "$workdir/nvidia.key"
curl -fsSL https://nvidia.github.io/libnvidia-container/stable/deb/nvidia-container-toolkit.list \
  -o "$workdir/nvidia.list"
sed 's#deb https://#deb [signed-by=/usr/share/keyrings/nvidia-container-toolkit-keyring.gpg] https://#g' \
  "$workdir/nvidia.list" > "$workdir/nvidia-signed.list"
install -m 0644 "$workdir/nvidia.gpg" /usr/share/keyrings/nvidia-container-toolkit-keyring.gpg
install -m 0644 "$workdir/nvidia-signed.list" /etc/apt/sources.list.d/nvidia-container-toolkit.list
apt-get update
apt-get install -y nvidia-container-toolkit
nvidia-ctk runtime configure --runtime=docker
systemctl restart docker

docker run --rm --gpus all --entrypoint nvidia-smi python:3.12-slim
