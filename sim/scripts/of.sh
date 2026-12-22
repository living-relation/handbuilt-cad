#!/bin/bash
# OpenFOAM (openfoam.org apt repo, newest openfoamNN package) in WSL/Ubuntu. Run as root. setup.ps1 part cfd runs it
# (DECISIONS 2026-12-22); safe to re-run: an installed openfoamNN is left as it is. Never removed by uninstall.
set -e
export DEBIAN_FRONTEND=noninteractive
if dpkg-query -W -f='${Status}\n' 'openfoam[0-9]*' 2>/dev/null | grep -q 'install ok installed'; then
  echo "OpenFOAM: already installed ($(dpkg-query -W -f='${Package} ${Version} ' 'openfoam[0-9]*' 2>/dev/null))"; exit 0
fi
while fuser /var/lib/dpkg/lock-frontend >/dev/null 2>&1 || pgrep -x apt-get >/dev/null; do sleep 5; done
. /etc/os-release
mkdir -p /etc/apt/keyrings
curl -fsSL https://dl.openfoam.org/gpg.key -o /etc/apt/keyrings/openfoam.asc
echo "deb [signed-by=/etc/apt/keyrings/openfoam.asc] http://dl.openfoam.org/ubuntu ${VERSION_CODENAME} main" > /etc/apt/sources.list.d/openfoam.list
apt-get update -qq
PKG=$(apt-cache search --names-only '^openfoam[0-9]+$' | awk '{print $1}' | sort -V | tail -1)
if [ -z "$PKG" ]; then echo "OpenFOAM: the openfoam.org repo has no package for Ubuntu ${VERSION_CODENAME}"; exit 1; fi
echo "OpenFOAM: installing $PKG"
apt-get install -y "$PKG"
