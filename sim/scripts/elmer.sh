#!/bin/bash
# Elmer FEM built from the official ElmerCSC source (no Ubuntu 26.04 package or PPA), into /opt/elmer, with
# ElmerSolver / ElmerGrid linked into /usr/local/bin. Run as root; about 15 minutes. setup.ps1 part cfd runs it
# (DECISIONS 2026-12-22); safe to re-run: an existing /opt/elmer build is left as it is. Never removed by uninstall.
# Pin: keep in step with cad-tools.lock.yaml (elmer).
set -e
export DEBIAN_FRONTEND=noninteractive
VER=26.2.1
SHA=2271444cabdc9ae6185df961d939359062d43b1940ac9a7463a2b8adf7e0009b
if [ -x /opt/elmer/bin/ElmerSolver ]; then
  ln -sf /opt/elmer/bin/ElmerSolver /usr/local/bin/ElmerSolver; ln -sf /opt/elmer/bin/ElmerGrid /usr/local/bin/ElmerGrid
  echo "Elmer: already built in /opt/elmer"; exit 0
fi
while fuser /var/lib/dpkg/lock-frontend >/dev/null 2>&1 || pgrep -x apt-get >/dev/null; do sleep 5; done
apt-get install -y --no-install-recommends cmake gfortran g++ make libblas-dev liblapack-dev ca-certificates curl
mkdir -p /opt/src && cd /opt/src
[ -f elmer.tgz ] || curl -fsSL -o elmer.tgz "https://github.com/ElmerCSC/elmerfem/archive/refs/tags/release-${VER}.tar.gz"
if ! echo "${SHA}  elmer.tgz" | sha256sum -c --quiet; then echo "Elmer: source sha256 is not the pinned ${SHA}; delete /opt/src/elmer.tgz and re-run"; exit 1; fi
rm -rf "elmerfem-release-${VER}" build && tar xzf elmer.tgz && mkdir build && cd build
cmake "../elmerfem-release-${VER}" -DCMAKE_INSTALL_PREFIX=/opt/elmer -DWITH_MPI=FALSE -DWITH_ELMERGUI=FALSE -DWITH_OpenMP=TRUE -DCMAKE_BUILD_TYPE=Release
make -j"$(nproc)"
make install
ln -sf /opt/elmer/bin/ElmerSolver /usr/local/bin/ElmerSolver; ln -sf /opt/elmer/bin/ElmerGrid /usr/local/bin/ElmerGrid
cd /opt/src && rm -rf build "elmerfem-release-${VER}"
echo "Elmer: built ${VER} into /opt/elmer"
