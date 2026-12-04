import os
from pathlib import Path
import subprocess


if __name__ == "__main__":
    directory = str(Path.cwd())
    script = "solve_model.jl"
    if os.name == "nt":
        command = ["wsl.exe", "--distribution", os.environ.get("BIPV_WSL_DISTRO", "Ubuntu-24.04"), "--user", "root",
                   "--cd", directory, "--exec", "/opt/bipv/run-spineopt", script]
    else:
        command = ["/opt/bipv/run-spineopt", script]
    with open("spineopt.log", "wb") as log:
        finished = subprocess.run(command, stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT)
    if finished.returncode:
        tail = Path("spineopt.log").read_text(encoding="utf-8", errors="replace").splitlines()[-30:]
        raise RuntimeError("\n".join(tail))
    print("SpineOpt and HiGHS finished. See spineopt.log and solver_status.json.")
