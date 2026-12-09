from pathlib import Path
import subprocess
import sys


def main():
    project = Path(__file__).resolve().parent
    for script in ("build_profiles.py", "verify_profiles.py"):
        subprocess.run([sys.executable, "-X", "utf8", script, "--output", "spine_results"],
                       cwd=project, check=True)


if __name__ == "__main__":
    main()
