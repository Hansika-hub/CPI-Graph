"""Set up and review CPI Graph on Windows, macOS or Linux."""
import argparse
import os
from pathlib import Path
import subprocess
import sys
import venv

ROOT = Path(__file__).resolve().parent
CRITICAL_TESTS = ["tests/test_checkvalues.py", "tests/test_history.py", "tests/test_fuel.py", "tests/test_workspace.py"]


def environment_python(environment, platform=None):
    platform = os.name if platform is None else platform
    return environment / ("Scripts/python.exe" if platform == "nt" else "bin/python")


def run(python, *arguments):
    environment = os.environ.copy()
    source = str(ROOT / "src")
    environment["PYTHONPATH"] = source + (os.pathsep + environment["PYTHONPATH"] if environment.get("PYTHONPATH") else "")
    subprocess.run([str(python), *arguments], cwd=ROOT, env=environment, check=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8502)
    parser.add_argument("--check-only", action="store_true", help="Install and verify without starting the dashboard")
    parser.add_argument("--skip-install", action="store_true", help="Reuse an already installed project environment")
    parser.add_argument("--full-tests", action="store_true", help="Run the entire regression suite")
    args = parser.parse_args()
    if not 1 <= args.port <= 65535:
        parser.error("--port must be between 1 and 65535")
    if sys.version_info < (3, 10):
        parser.error("Python 3.10 or newer is required")
    environment = ROOT / ".venv"
    python = environment_python(environment)
    try:
        if not python.is_file():
            if environment.exists():
                raise RuntimeError("The existing .venv is incomplete or belongs to another operating system. Move it aside and retry.")
            print("Creating the project environment…", flush=True)
            venv.EnvBuilder(with_pip=True).create(environment)
        if not args.skip_install:
            print("Installing project dependencies…", flush=True)
            run(python, "-m", "pip", "install", "-e", ".[dev,history,ui]")
        print("Verifying the archived release…", flush=True)
        run(python, "-m", "cpigraph.pipeline.verify_release")
        tests = [] if args.full_tests else CRITICAL_TESTS
        run(python, "-m", "pytest", "-q", *tests)
        if not args.check_only:
            print(f"Open http://127.0.0.1:{args.port}/", flush=True)
            run(python, "-m", "streamlit", "run", "src/cpigraph/ui/history_app.py",
                "--server.address", "127.0.0.1", "--server.port", str(args.port))
    except KeyboardInterrupt:
        return 130
    except (OSError, RuntimeError, subprocess.CalledProcessError) as error:
        print(f"Review stopped: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
