"""Start the PromptHost Docker services from the PyCharm project."""
from pathlib import Path
import subprocess

if __name__ == "__main__":
    app_dir = Path(__file__).resolve().parent
    subprocess.run(["docker", "compose", "up", "-d", "--build", "--wait"], cwd=app_dir, check=True)
