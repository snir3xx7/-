"""TEST DOUBLE of a local OpenAI-compatible chat server (stdlib only). Not a model.

Returns schema-shaped JSON so the studio's agent path (input scoping, output
validation, retry on invalid output, source labelling) can be exercised.
Set {"invalid_next": N} via POST /mock/config to return N invalid outputs.
"""
import json
import re
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

STATE = {"calls": 0, "invalid_next": 0, "last_user": "", "reject_json_object": False, "images": 0,
         "identity_scores": [], "identity_calls": 0, "unloaded": []}


def answer(system: str, user: str) -> dict:
    if "find every real person" in system:
        STATE["people_calls"] = STATE.get("people_calls", 0) + 1
        # pixels of the copy that was sent (a real Qwen2.5-VL answers in pixels), two people left to right
        return STATE.get("people_answer") or {"people": [
            {"box": [620, 60, 980, 760], "face": [720, 90, 880, 260], "who": "woman in a red coat"},
            {"box": [40, 100, 400, 760], "face": [140, 130, 300, 300], "who": "man with glasses"}]}
    if "הכן 3 שוטים" in user:
        return {"shots": [{"description": f"MOCK תיאור {i}", "shot_type": "Wide shot", "prompt": f"MOCK prompt {i}"}
                          for i in range(1, 4)]}
    if "request interpreter" in system:
        msg = user.split("New message (Hebrew):")[-1]
        if "תסיים" in msg:
            return {"action": "status"}
        if "דרמטי" in msg:
            return {"action": "edit_shot", "shot": 2, "instruction": "זווית נמוכה, תאורה דרמטית"}
        if "משהו" in msg:
            return {"action": "ask", "question": "MOCK: לאיזה שוט התכוונת?"}
        return {"action": "none"}
    if "decide what happens in a 5-10 second vertical video" in system:
        # MOCK of "improve my idea" from one photo
        STATE["photo_idea_calls"] = STATE.get("photo_idea_calls", 0) + 1
        return {"idea_he": "MOCK: מחייך למצלמה ומנופף לשלום, המצלמה מתקרבת לאט.", "added_he": ["MOCK חיוך"],
                "ideas_he": ["MOCK כיוון 1", "MOCK כיוון 2", "MOCK כיוון 3"]}
    if "You check a short generated video made from one photo" in system:
        # MOCK of the combined one-photo check: likeness score from the same queue, always one small remark
        STATE["identity_calls"] += 1
        STATE["photo_qc_calls"] = STATE.get("photo_qc_calls", 0) + 1
        sc = STATE["identity_scores"].pop(0) if STATE["identity_scores"] else 9
        return {"action_ok": False, "artifacts": ["MOCK hand blur"], "notes": "MOCK",
                "same_person_score": sc, "differences_he": "" if sc >= 7 else "MOCK: שיער אחר"}
    if "compare a character reference picture" in system:
        STATE["identity_calls"] += 1
        STATE["ref_identity_calls"] = STATE.get("ref_identity_calls", 0) + 1
        # ref_identity_scores: a queue for this check only (a new still against the photo), so a test can set
        # it without racing the video checks that read identity_scores
        if STATE.get("ref_identity_scores"):
            sc = STATE["ref_identity_scores"].pop(0)
        else:
            sc = STATE["identity_scores"].pop(0) if STATE["identity_scores"] else 9
        return {"present": sc > 0, "score": sc, "differences_he": "" if sc >= 7 else "MOCK: שיער אחר"}
    if "rate single video frames" in system:
        return {"score": 7, "why_he": "MOCK: קומפוזיציה ברורה", "tags": ["mock"]}
    if '"BriefOut"' in system or "title\": \"BriefOut" in system:
        return {"concept": "MOCK: פתיחה מסתורית", "concept_en": "MOCK sunset over a calm sea", "logline": "MOCK logline", "audience": "MOCK קהל", "tone": "MOCK טון",
                "constraints": ["MOCK"], "deliverables": ["MP4"],
                # the shape a real local model (inkling-2-mini) returned on the user's Mac
                "assumptions": [{"item": "MOCK משך", "value": "10 שניות"}]}
    if "LookOut" in system:
        return {"characters": [{"name": "MOCK דנה", "kind": "person", "look": "אישה בשנות ה־30, מעיל אדום",
                                "look_en": "woman in her 30s, short black hair, red wool coat", "shots": [1, "S02"]}],
                "locations": [{"name": "MOCK חוף", "description": "חוף ים בשקיעה",
                               "description_en": "sandy beach at sunset, calm sea", "shots": "1"},
                              {"name": "MOCK בית קפה", "description": "בית קפה קטן", "description_en": "small cafe"}],
                "props": [{"name": "MOCK מטריה", "description": "מטריה צהובה", "description_en": "yellow umbrella",
                           "shots": [3]}]}
    if "BoardOut" in system:
        m = re.search(r"exactly (\d+) shots", system)
        n = int(m.group(1)) if m else 5
        try:
            ts = json.loads(user).get("template_shots")
            if ts:
                n = len(ts)
        except Exception:
            pass
        return {"shots": [{"title": f"MOCK {i + 1}", "duration": 4, "frame_size": "Wide shot", "angle": "Eye level",
                           "camera_move": "Static", "lighting": "Soft key light", "composition": "Centered",
                           "action": f"MOCK פעולה {i + 1}", "action_en": f"MOCK action {i + 1}", "audio": ""}
                          for i in range(n)]}
    if "ScriptOut" in system:
        # objects where text was asked for: also seen from the real model on the user's Mac
        return {"structure": {"title": "Opening", "type": "scene"}, "text": [{"shot": 1, "line": "MOCK תסריט"}],
                "narration": "", "dialogue": ""}
    if "PromptsOut" in system:
        shots = json.loads(user).get("shots", [])
        plain = STATE.get("prompt_plain")  # like the real model on the Mac: paraphrases the shot size away
        return {"prompts": [{"shot_id": s["id"], "main": "MOCK a nice cinematic prompt" if plain else
                             f"MOCK {s.get('frame_size')} {s.get('camera_move')} prompt",
                             "conservative": "MOCK c", "cinematic": "MOCK k", "explanation_he": "MOCK הסבר"}
                            for s in shots]}
    if "ShotPatchOut" in system:
        return {"patch": {"frame_size": "Extreme close-up"}, "explanation_he": "MOCK"}
    return {"text": "MOCK"}


class H(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _json(self, obj, code=200):
        b = json.dumps(obj, ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def do_GET(self):
        if self.path.endswith("/models"):
            return self._json({"data": [{"id": "mock-model"}]})
        if self.path == "/mock/state":
            return self._json(STATE)
        if self.path == "/api/version":  # Ollama-style endpoints
            return self._json({"version": "0.0.0-mock"})
        if self.path == "/api/ps":  # Ollama: models loaded in memory
            return self._json({"models": [{"name": "mock-model"}]})
        if self.path == "/api/tags":
            return self._json({"models": [{"name": "mock-model"}]})
        self._json({}, 404)

    def do_POST(self):
        n = int(self.headers.get("Content-Length") or 0)
        body = json.loads(self.rfile.read(n) or b"{}")
        if self.path == "/mock/config":
            STATE.update(body)
            return self._json(STATE)
        if self.path == "/api/generate" and body.get("keep_alive") == 0:
            STATE["unloaded"].append(body.get("model"))
            return self._json({"done": True, "done_reason": "unload"})
        if self.path == "/api/show":
            return self._json({"capabilities": ["completion", "vision"]})
        STATE["calls"] += 1
        STATE["last_model"] = body.get("model")
        if STATE["reject_json_object"] and (body.get("response_format") or {}).get("type") == "json_object":
            return self._json({"error": "'response_format.type' must be 'json_schema' or 'text'"}, 400)
        msgs = body.get("messages", [])
        system = next((m["content"] for m in msgs if m["role"] == "system"), "")
        user = next((m["content"] for m in reversed(msgs) if m["role"] == "user"), "")
        n_img = 0
        if isinstance(user, list):
            n_img = sum(1 for p in user if p.get("type") == "image_url")
            STATE["images"] += n_img
            utext = " ".join(p.get("text", "") for p in user if p.get("type") == "text")
            if not body.get("response_format") and "Return JSON" not in system:
                content = "red" if "main color" in utext else f"MOCK-VISION: ראיתי {n_img} תמונות"
                return self._json({"choices": [{"message": {"role": "assistant", "content": content}}]})
        STATE["last_user"] = user if isinstance(user, str) else "[multimodal]"
        if STATE["invalid_next"] > 0:
            STATE["invalid_next"] -= 1
            content = '{"oops": true}'
        elif body.get("response_format") or "Return JSON" in system:
            ut = user if isinstance(user, str) else " ".join(p.get("text", "") for p in user if p.get("type") == "text")
            content = json.dumps(answer(system, ut), ensure_ascii=False)
        else:
            content = "MOCK: תשובת מודל מקומי מדומה"
        self._json({"choices": [{"message": {"role": "assistant", "content": content}}]})


if __name__ == "__main__":
    ThreadingHTTPServer(("127.0.0.1", int(sys.argv[1] if len(sys.argv) > 1 else 11999)), H).serve_forever()
