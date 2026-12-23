"""A stand-in for the Messages API: plays scripted tool calls and records every request body.

usage: mock_api.py PORT STEPS.json LOG.jsonl
STEPS is a list; each step is {"tool": name, "input": {...}} or {"text": "..."}.
"""
import json
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

port, steps, log = int(sys.argv[1]), json.load(open(sys.argv[2], encoding="utf-8")), sys.argv[3]


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_HEAD(self):
        self.send_response(200)
        self.end_headers()

    do_GET = do_HEAD

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        with open(log, "a", encoding="utf-8") as f:
            f.write(json.dumps({"path": self.path, "body": body}) + "\n")
        if "count_tokens" in self.path:
            return self.reply("application/json", json.dumps({"input_tokens": 1}))
        main = any(t.get("name") == "Read" for t in body.get("tools", []))
        done = sum(1 for m in body.get("messages", []) if m["role"] == "assistant")
        step = steps[done] if main and done < len(steps) else {"text": "done"}
        if "tool" in step:
            start = {"type": "tool_use", "id": f"toolu_{done:04d}", "name": step["tool"], "input": {}}
            delta, stop = {"type": "input_json_delta", "partial_json": json.dumps(step["input"])}, "tool_use"
        else:
            start, delta, stop = {"type": "text", "text": ""}, {"type": "text_delta", "text": step["text"]}, "end_turn"
        message = {"id": f"msg_{done:04d}", "type": "message", "role": "assistant", "model": body.get("model"), "content": [],
                   "stop_reason": None, "stop_sequence": None, "usage": {"input_tokens": 1, "output_tokens": 1}}
        events = [
            {"type": "message_start", "message": message},
            {"type": "content_block_start", "index": 0, "content_block": start},
            {"type": "content_block_delta", "index": 0, "delta": delta},
            {"type": "content_block_stop", "index": 0},
            {"type": "message_delta", "delta": {"stop_reason": stop, "stop_sequence": None}, "usage": {"output_tokens": 1}},
            {"type": "message_stop"},
        ]
        self.reply("text/event-stream", "".join(f"event: {e['type']}\ndata: {json.dumps(e)}\n\n" for e in events))

    def reply(self, kind, text):
        data = text.encode()
        self.send_response(200)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)


ThreadingHTTPServer(("127.0.0.1", port), Handler).serve_forever()
