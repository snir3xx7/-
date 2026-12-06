"""Tiny HTTP client for tests (stdlib only)."""
import json
import time
import urllib.request
import urllib.error
import uuid


class Client:
    def __init__(self, port, token, origin=True):
        self.base = f"http://127.0.0.1:{port}"
        self.token = token
        self.origin = origin

    def req(self, method, path, body=None, headers=None, raw=False, expect=None):
        h = {"X-Studio-Token": self.token}
        if self.origin:
            h["Origin"] = self.base
        if headers:
            h.update(headers)
        data = None
        if body is not None and not isinstance(body, bytes):
            data = json.dumps(body).encode()
            h["Content-Type"] = "application/json"
        elif isinstance(body, bytes):
            data = body
        r = urllib.request.Request(self.base + path, data=data, headers=h, method=method)
        try:
            with urllib.request.urlopen(r, timeout=600) as resp:
                b = resp.read()
                code = resp.status
        except urllib.error.HTTPError as e:
            b = e.read()
            code = e.code
        if expect == "any":
            pass
        elif expect is not None:
            assert code == expect, f"{method} {path}: expected {expect} got {code}: {b[:300]!r}"
        elif code >= 400:
            raise AssertionError(f"{method} {path}: {code} {b[:500]!r}")
        if raw:
            return code, b
        try:
            return json.loads(b.decode() or "null")
        except Exception:
            return b.decode()

    def get(self, p, **kw):
        return self.req("GET", p, **kw)

    def post(self, p, body=None, **kw):
        return self.req("POST", p, body if body is not None else {}, **kw)

    def patch(self, p, body, **kw):
        return self.req("PATCH", p, body, **kw)

    def upload(self, pid, path, role="auto", name=None, expect=None):
        boundary = uuid.uuid4().hex
        data = open(path, "rb").read()
        name = name or path.split("/")[-1]
        body = (f"--{boundary}\r\nContent-Disposition: form-data; name=\"role\"\r\n\r\n{role}\r\n"
                f"--{boundary}\r\nContent-Disposition: form-data; name=\"file\"; filename=\"{name}\"\r\n"
                f"Content-Type: application/octet-stream\r\n\r\n").encode() + data + f"\r\n--{boundary}--\r\n".encode()
        return self.req("POST", f"/api/projects/{pid}/upload", body,
                        headers={"Content-Type": f"multipart/form-data; boundary={boundary}"}, expect=expect)

    def wait_jobs(self, pid, timeout=300, ok_states=("succeeded", "failed", "cancelled")):
        t0 = time.time()
        while time.time() - t0 < timeout:
            js = self.get(f"/api/jobs?project_id={pid}")["jobs"]
            if all(j["status"] in ok_states for j in js):
                return js
            time.sleep(0.5)
        raise AssertionError("jobs did not finish: " + str([(j["title"], j["status"]) for j in js]))
