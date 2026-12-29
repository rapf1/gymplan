"""Stop hook: kirim Claude balik kerja sekali kalau test backend gagal."""
import json
import os
import subprocess
import sys
from pathlib import Path

root = Path(os.environ.get("CLAUDE_PROJECT_DIR") or Path(__file__).resolve().parents[2])
try:
    data = json.load(sys.stdin)
except ValueError:
    data = {}

run = subprocess.run(
    [sys.executable, "-m", "pytest", "-q"],
    cwd=root / "backend",
    capture_output=True,
    text=True,
)
if run.returncode == 0:
    sys.exit(0)

output = (run.stdout + run.stderr)[-3000:]
if "No module named pytest" in output or data.get("stop_hook_active"):
    # Jangan bikin loop: cukup kasih tahu.
    print(json.dumps({"systemMessage": "Test backend belum lulus. Cek: python -m pytest -q"}))
    sys.exit(0)

print(output, file=sys.stderr)
sys.exit(2)
