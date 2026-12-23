"""Prints what the session sent: show.py LOG.jsonl"""
import json
import sys
sys.stdout.reconfigure(encoding="utf-8")
last = None
for line in open(sys.argv[1], encoding="utf-8"):
    body = json.loads(line)["body"]
    if any(t.get("name") == "Read" for t in body.get("tools", [])):
        last = body
print("TOOLS", [t["name"] for t in last["tools"]])
for m in last["messages"]:
    if m["role"] == "assistant":
        for b in m["content"]:
            print("CALL", b.get("name"), json.dumps(b.get("input"), ensure_ascii=False))
    else:
        for b in m["content"] if isinstance(m["content"], list) else []:
            if b["type"] == "tool_result":
                print("  RESULT", json.dumps(b["content"], ensure_ascii=False)[:900])
