#!/usr/bin/env bash
set -euo pipefail

MEKO_VERSION="${MEKO_VERSION:-1.20261207.0}"
INSTALL_DIR="${MEKO_INSTALL_DIR:-/tmp/meko-install}"
ARCH="$(uname -m)"
OS="$(uname -s | tr '[:upper:]' '[:lower:]')"

case "${OS}-${ARCH}" in
  linux-x86_64)  ASSET="meko-${MEKO_VERSION}-linux-x64.tar.gz" ;;
  linux-aarch64) ASSET="meko-${MEKO_VERSION}-linux-arm64.tar.gz" ;;
  darwin-arm64)  ASSET="meko-${MEKO_VERSION}-darwin-arm64.tar.gz" ;;
  *)
    echo "Unsupported platform: ${OS}-${ARCH}" >&2
    exit 1
    ;;
esac

BASE_URL="https://github.com/yugabyte/meko/releases/download/meko-v${MEKO_VERSION}"
mkdir -p "${INSTALL_DIR}"
cd "${INSTALL_DIR}"

curl -fsSLO "${BASE_URL}/SHA256SUMS"
curl -fsSLO "${BASE_URL}/${ASSET}"
grep " ${ASSET}\$" SHA256SUMS | sha256sum -c -
tar -xzf "${ASSET}"

echo "Installed verified Meko ${MEKO_VERSION} at ${INSTALL_DIR}/meko-${MEKO_VERSION}/bin/meko"
