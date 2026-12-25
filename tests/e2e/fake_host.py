#!/usr/bin/python3
"""Stands in for the app: records requests and gives canned answers."""
import json, os, struct, sys, time

folder = os.path.dirname(os.path.abspath(__file__))
while header := sys.stdin.buffer.read(4):
    message = json.loads(sys.stdin.buffer.read(struct.unpack("=I", header)[0]))
    with open(f"{folder}/requests.jsonl", "a") as log:
        log.write(json.dumps(message) + "\n")
    payload, ok = {}, True
    if message["type"] == "probe":
        time.sleep(0.3)
        if message["payload"].get("page_only") and "127.0.0.1" in message["payload"]["url"]:
            ok = False
        payload = {"url": message["payload"]["url"], "site": "s", "media_id": "1", "title": "<b>Title</b>",
                   "thumbnail_url": "", "heights": [{"height": 1080, "size": 26000000}, {"height": 720, "size": 13000000}], "existing": None}
    if message["type"] == "enqueue":
        payload = {"job_id": "j", "existing": False}
    reply = {"v": 1, "id": message["id"], "ok": ok, "payload": payload, "error_code": "unsupported"}
    data = json.dumps(reply).encode()
    sys.stdout.buffer.write(struct.pack("=I", len(data)) + data)
    sys.stdout.buffer.flush()
