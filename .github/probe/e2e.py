"""Runs a headless Claude Code session against mock_api.py: e2e.py WORKDIR STEPS.json LOG.jsonl PLUGIN_DIR..."""
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

work, steps, log, plugins = sys.argv[1], sys.argv[2], sys.argv[3], sys.argv[4:]
port = "8765"
here = Path(__file__).resolve().parent
server = subprocess.Popen([sys.executable, str(here / "mock_api.py"), port, steps, log])
time.sleep(1)
env = dict(os.environ, ANTHROPIC_BASE_URL=f"http://127.0.0.1:{port}", ANTHROPIC_API_KEY="sk-ant-mock",
           CLAUDE_CONFIG_DIR=tempfile.mkdtemp(prefix="cfg"), CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC="1", DISABLE_AUTOUPDATER="1")
for name in ("CLAUDECODE", "CLAUDE_CODE_ENTRYPOINT", "CLAUDE_CODE_SESSION_ID", "CLAUDE_CODE_OAUTH_TOKEN"):
    env.pop(name, None)
claude = shutil.which("claude")
args = [claude, "-p", "go", "--permission-mode", os.environ.get("E2E_MODE", "bypassPermissions"), "--model", "claude-sonnet-4-5",
        "--debug-file", log + ".debug"]
for p in plugins:
    args += ["--plugin-dir", p]
try:
    ran = subprocess.run(args, cwd=work, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=240)
    print("claude exit", ran.returncode, ran.stdout.decode("utf-8", "replace")[-1500:])
finally:
    server.kill()
