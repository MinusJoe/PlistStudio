"""Build a standalone GUI executable with the current Python environment."""
from pathlib import Path
import os
import subprocess
import sys

def run(*args):
    subprocess.run([sys.executable, *args], check=True)

if __name__ == '__main__':
    os.chdir(Path(__file__).resolve().parent)
    os.environ["QT_QPA_PLATFORM"] = "offscreen"
    os.environ["PYINSTALLER_CONFIG_DIR"] = str(Path("build/cache").resolve())
    run("-m", "unittest", "discover", "-q")
    run("art.py")
    run("-m", "PyInstaller", "--name", "PlistStudio", "--noconfirm", "--clean",
        "--onefile", "--windowed", "--noupx", "--icon", "PlistStudio.ico",
        "--version-file", "version.txt", "--add-data", "licenses:licenses",
        "--log-level", "WARN", "main.py")
    file = Path("dist/PlistStudio.exe")
    print(file.resolve(), f"{file.stat().st_size/1048576:.2f} MiB")
