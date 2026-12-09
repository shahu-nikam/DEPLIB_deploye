"""
Module 4 - Deployment Engine  (+ Module 3 - Project Upload validation)

Responsible for:
- validating an uploaded Flask project (structure check)
- extracting the ZIP into the user's workspace
- creating an isolated virtual environment and installing requirements.txt
- launching `flask run` inside that venv, bound to a port handed to us
  by the Dynamic Port Manager, with output captured to a log file
"""
import os
import sys
import venv
import zipfile
import shutil
import subprocess
from datetime import datetime

REQUIRED_FILES = ["app.py", "requirements.txt"]
RECOMMENDED_DIRS = ["templates", "static"]


class ValidationError(Exception):
    pass


def validate_zip_structure(zip_path):
    """
    Inspect the archive without extracting it. Confirms app.py and
    requirements.txt are present. Returns a report dict; raises
    ValidationError if a required file is missing.
    """
    if not zipfile.is_zipfile(zip_path):
        raise ValidationError("Uploaded file is not a valid ZIP archive.")

    with zipfile.ZipFile(zip_path) as zf:
        names = zf.namelist()
        # normalize: some archives wrap everything in a top-level folder
        flat_names = {os.path.basename(n).lower(): n for n in names if not n.endswith("/")}
        top_dirs = {n.split("/")[0] for n in names if "/" in n}

        missing = [f for f in REQUIRED_FILES if f.lower() not in flat_names and
                   not any(n.lower().endswith("/" + f.lower()) for n in names)]
        if missing:
            raise ValidationError(f"Missing required file(s): {', '.join(missing)}")

        found_dirs = [d for d in RECOMMENDED_DIRS if d in top_dirs or
                      any(n.lower().startswith(d + "/") or ("/" + d + "/") in n.lower() for n in names)]

        file_count = len([n for n in names if not n.endswith("/")])
        total_size = sum(zi.file_size for zi in zf.infolist())

        return {
            "file_count": file_count,
            "size_kb": round(total_size / 1024, 2),
            "found_dirs": found_dirs,
            "missing_recommended": [d for d in RECOMMENDED_DIRS if d not in found_dirs],
        }


def extract_project(zip_path, dest_dir):
    os.makedirs(dest_dir, exist_ok=True)
    with zipfile.ZipFile(zip_path) as zf:
        for member in zf.infolist():
            member_path = os.path.abspath(os.path.join(dest_dir, member.filename))

            if not member_path.startswith(os.path.abspath(dest_dir)):
                raise ValidationError("Unsafe ZIP archive detected.")

            zf.extract(member, dest_dir)

    # if the zip wrapped everything in one folder, flatten it
    entries = os.listdir(dest_dir)
    if len(entries) == 1 and os.path.isdir(os.path.join(dest_dir, entries[0])):
        inner = os.path.join(dest_dir, entries[0])
        if os.path.exists(os.path.join(inner, "app.py")):
            for item in os.listdir(inner):
                shutil.move(os.path.join(inner, item), os.path.join(dest_dir, item))
            shutil.rmtree(inner)

    return dest_dir


def count_dependencies(project_dir):
    req_path = os.path.join(project_dir, "requirements.txt")
    if not os.path.exists(req_path):
        return 0
    with open(req_path, "r", errors="ignore") as f:
        lines = [l.strip() for l in f if l.strip() and not l.strip().startswith("#")]
    return len(lines)


def build_virtualenv(project_dir, timeout=180, log_file=None):
    """
    Creates .venv inside the project directory and installs requirements.txt.
    Returns the path to the venv's python executable.
    """
    venv_dir = os.path.join(project_dir, ".venv")
    if not os.path.exists(venv_dir):
        venv.EnvBuilder(with_pip=True, clear=True).create(venv_dir)

    bin_dir = "Scripts" if os.name == "nt" else "bin"
    venv_python = os.path.join(venv_dir, bin_dir, "python" + (".exe" if os.name == "nt" else ""))

    req_path = os.path.join(project_dir, "requirements.txt")
    log = open(log_file, "a") if log_file else subprocess.DEVNULL
    try:
        if os.path.exists(req_path) and os.path.getsize(req_path) > 0:
            subprocess.run(
                [venv_python, "-m", "pip", "install", "--quiet", "--disable-pip-version-check",
                 "-r", req_path],
                stdout=log, stderr=log, timeout=timeout, check=True,
            )
        # always ensure flask itself is present, even if omitted from requirements.txt
        if not os.path.exists(req_path):
            subprocess.run(
                [
                    venv_python,
                    "-m",
                    "pip",
                    "install",
                    "--quiet",
                    "--disable-pip-version-check",
                    "flask",
                ],
                stdout=log,
                stderr=log,
                timeout=timeout,
                check=True,
            )
    finally:
        if log_file:
            log.close()

    return venv_python


def launch_flask_app(project_dir, venv_python, port, log_path):
    """
    Launches `flask run` inside the project's venv, bound to 0.0.0.0:<port>,
    with stdout/stderr appended to log_path. Returns the subprocess.Popen handle.
    """
    app_file = os.path.join(project_dir, "app.py")

    if not os.path.exists(app_file):
        raise ValidationError("app.py not found.")
    env = os.environ.copy()
    env["FLASK_APP"] = "app.py"
    env["FLASK_RUN_HOST"] = "0.0.0.0"
    env["FLASK_RUN_PORT"] = str(port)
    env["PORT"] = str(port)  # in case the app reads PORT itself

    log_file = open(log_path, "a")
    log_file.write(f"\n----- launch attempt {datetime.utcnow().isoformat()} on port {port} -----\n")
    log_file.flush()

    process = subprocess.Popen(
        [venv_python, "-m", "flask", "run"],
        cwd=project_dir,
        env=env,
        stdout=log_file,
        stderr=subprocess.STDOUT,
        start_new_session=True
    )
    return process
