"""Lays out a work folder and the experiments: win_plan.py WORK SPY_DIR STEPS_OUT"""
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

work, spy, steps_out = Path(sys.argv[1]), Path(sys.argv[2]), Path(sys.argv[3])
work.mkdir(parents=True, exist_ok=True)
csv = "name,patient_no,memo\nJohn Carter,P-100101,x\nMary Jones,P-100102,y\nAlan Smith,P-100103,z\n"
for name in ("patients list.csv", "long patients.jsonl"):
    (work / name).write_text(csv, encoding="utf-8")
(work / ".deid" / "state").mkdir(parents=True, exist_ok=True)
(work / ".deid" / "state" / "map.sqlite").write_text("STATE")
out = Path(os.environ["RUNNER_TEMP"]) / "outside dir"
out.mkdir(exist_ok=True)
(out / "outside list.csv").write_text(csv, encoding="utf-8")
print(subprocess.run(f'dir /x "{work}" & dir /x /a "{out}" & where python python3 py & ver & chcp & dir "%LOCALAPPDATA%\\Microsoft\\WindowsApps"', shell=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT).stdout.decode("cp437"))
import ctypes
def short(p):
    buf = ctypes.create_unicode_buffer(1000)
    ctypes.windll.kernel32.GetShortPathNameW(str(p), buf, 1000)
    return buf.value
w, o = str(work), str(out)
tools = Path(os.environ["RUNNER_TEMP"]) / "tools"
tools.mkdir(exist_ok=True)
(tools / "onlybat.bat").write_text("@echo off\r\necho BAT %*\r\n")
(tools / "both.bat").write_text("@echo off\r\necho BOTH-BAT %*\r\n")
shutil.copy(r"C:\Windows\System32\whoami.exe", work / "planted.exe")
shutil.copy(r"C:\Windows\System32\whoami.exe", work / "python.exe")
shutil.copy(r"C:\Windows\System32\whoami.exe", tools / "both.exe")
dump = "import sys; print(sys.executable, ascii(sys.argv[1:]))"
nasty = ["a b", "x&y", "100%PATH%", "^caret", 'q"uote', "tail\\", "a b\\", "", "\ud64d\uae38\ub3d9", "p|q", "(x)", "!x!", "$x`y"]
io = "import sys; t=sys.stdin.read(); print(sys.stdin.encoding, sys.stdout.encoding, ascii(t))"
plan = [
    {"run": ["python", "-c", dump, *nasty]}, {"run": ["python", "-c", dump, *nasty], "init": {"cwd": str(spy)}},
    {"run": ["python3", "-c", dump, "a b"]}, {"run": ["py", "-3", "-c", dump, "a b"]}, {"run": ["py", "-c", dump, "a b"]},
    {"run": [sys.executable, "-c", dump, *nasty]}, {"run": [sys.executable.replace("\\", "/"), "-c", dump, "a b"]},
    {"run": [str(tools / "onlybat.bat"), *nasty]}, {"run": ["onlybat", *nasty[:4]]}, {"run": ["both", "/upn"]},
    {"run": ["planted"]}, {"run": ["planted"], "init": {"cwd": str(spy)}}, {"run": [str(work / "planted.exe")]},
    {"run": [str(Path(os.environ["GITHUB_WORKSPACE"]) / "bin" / "python"), "-V"]},
    {"run": [sys.executable, "-c", io], "init": {"stdin": "\ud64d\uae38\ub3d9\n"}},
    {"run": [sys.executable, "-c", "print('\ud64d\uae38\ub3d9')"]},
    {"run": [os.path.expandvars(r"%LOCALAPPDATA%\Microsoft\WindowsApps\python3.exe"), "-c", dump]},
]
gitbash = "/" + w[0].lower() + w[2:].replace("\\", "/")
for p in (w + "\\patients list.csv", w.upper() + "\\PATIENTS LIST.CSV", short(work / "patients list.csv"), short(work / "long patients.jsonl"),
          w + "\\patients list.csv::$DATA", w + "\\patients list.csv.", w + "\\patients list.csv ", w + ".\\patients list.csv",
          "\\\\?\\" + w + "\\patients list.csv", "\\\\.\\" + w + "\\patients list.csv", "//?/" + w.replace("\\", "/") + "/patients list.csv",
          gitbash + "/patients list.csv", "\\\\localhost\\" + w[0] + "$" + w[2:] + "\\patients list.csv", short(work / ".deid" / "state" / "map.sqlite"),
          w + "\\.DEID\\State\\MAP.sqlite", "patients list.csv", w[2:] + "\\patients list.csv", w[:2] + "patients list.csv"):
    plan.append({"stat": p})
(spy / "plan.json").write_text(json.dumps(plan), encoding="utf-8")
reads = [s["stat"] for s in plan if "stat" in s]
steps = [{"tool": "Read", "input": {"file_path": p}} for p in reads]
steps += [
    {"tool": "PowerShell", "input": {"command": 'Get-Content "patients list.csv"; Get-Location', "description": "read"}},
    {"tool": "Bash", "input": {"command": "pwd; ls -a /; cat '" + gitbash + "/patients list.csv'; type python; cygpath -w /tmp; echo $HOME", "description": "read"}},
    {"tool": "Grep", "input": {"pattern": "Carter", "path": w, "output_mode": "content"}},
    {"text": "ok"},
]
steps_out.write_text(json.dumps(steps), encoding="utf-8")
