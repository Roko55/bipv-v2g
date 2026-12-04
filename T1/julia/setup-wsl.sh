#!/bin/bash
set -euo pipefail

if [ "$#" -ne 2 ]; then
    echo "Usage: setup-wsl.sh PATH_TO_VERIFIED_JULIA_ARCHIVE PATH_TO_PROJECT_JULIA_DIRECTORY" >&2
    exit 2
fi

export DEBIAN_FRONTEND=noninteractive
apt-get update
apt-get install -y --no-install-recommends ca-certificates python3-venv libpython3.12t64
mkdir -p /opt/bipv/env
tar -xzf "$1" -C /opt/bipv
cp "$2/Project.toml" "$2/Manifest.toml" /opt/bipv/env/
python3 -m venv /opt/bipv/python
/opt/bipv/python/bin/pip install --disable-pip-version-check spinedb_api==0.36.8

cat > /opt/bipv/run-spineopt <<'EOF'
#!/bin/bash
set -euo pipefail
export JULIA_DEPOT_PATH=/opt/bipv/julia-depot
export JULIA_NUM_PRECOMPILE_TASKS=2
export PYTHON=/opt/bipv/python/bin/python
exec /opt/bipv/julia-1.10.10/bin/julia --startup-file=no --project=/opt/bipv/env "$@"
EOF
chmod +x /opt/bipv/run-spineopt
JULIA_PKG_PRECOMPILE_AUTO=0 /opt/bipv/run-spineopt -e 'using Pkg; Pkg.instantiate(); Pkg.build("PyCall"); using SpineOpt, HiGHS'
