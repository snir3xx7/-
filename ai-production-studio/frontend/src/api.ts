// Minimal API client. The session cookie (HttpOnly) is set by /launch; the
// server also checks Origin on every change, so other web pages can't send commands.

export class ApiError extends Error {
  status: number;
  constructor(msg: string, status: number) {
    super(msg);
    this.status = status;
  }
}

async function call<T = any>(method: string, path: string, body?: any): Promise<T> {
  const init: RequestInit = { method, credentials: "same-origin", headers: {} };
  if (body instanceof FormData) init.body = body;
  else if (body !== undefined) {
    init.body = JSON.stringify(body);
    (init.headers as any)["Content-Type"] = "application/json";
  }
  const r = await fetch(path, init);
  const text = await r.text();
  let data: any = null;
  try {
    data = text ? JSON.parse(text) : null;
  } catch {
    data = text;
  }
  if (!r.ok) throw new ApiError((data && data.error) || `שגיאה ${r.status}`, r.status);
  return data as T;
}

export const api = {
  get: <T = any>(p: string) => call<T>("GET", p),
  post: <T = any>(p: string, b: any = {}) => call<T>("POST", p, b),
  patch: <T = any>(p: string, b: any) => call<T>("PATCH", p, b),
  del: <T = any>(p: string) => call<T>("DELETE", p),
  upload: (pid: string, file: File, role: string) => {
    const fd = new FormData();
    fd.append("role", role);
    fd.append("file", file);
    return call("POST", `/api/projects/${pid}/upload`, fd);
  },
};

export const fileUrl = (pid: string, rel?: string | null) =>
  rel ? `/api/data/projects/${pid}/${rel.split("/").map(encodeURIComponent).join("/")}` : "";
export const dataUrl = (rel?: string | null) =>
  rel ? `/api/data/${rel.split("/").map(encodeURIComponent).join("/")}` : "";

export type Doc = any;

export const ORIGIN_HE: Record<string, string> = {
  demo: "דמו סינתטי — לא פלט מודל",
  comfyui: "נוצר במודל (ComfyUI)",
  "mlx-still": "סטיל ממודל MLX",
  ltx: "נוצר במודל (LTX-2.3)",
  h3: "נוצר במודל (MiniMax H3)",
  upload: "חומר שהועלה",
  still: "סטיל",
};

export const STATUS_HE: Record<string, string> = {
  queued: "בתור",
  running: "רץ",
  succeeded: "הסתיים",
  failed: "נכשל",
  cancelled: "בוטל",
  held: "מושהה",
  blocked: "ממתין לשלב שנכשל",
  planned: "מתוכנן",
  take_ready: "טייק מוכן",
  take_selected: "טייק נבחר",
  take_rejected: "טייק נפסל",
  needs_review: "דורש בדיקה",
  changed_after_take: "שונה אחרי טייק",
  pending: "ממתין",
  approved: "אושר",
  rejected: "נדחה",
  active: "פעיל",
  waiting: "ממתין לאישור",
  done: "הושלם",
  superseded: "הוחלף",
  info: "לידיעה",
  pass: "עבר",
  warn: "אזהרה",
  fail: "נכשל",
  skipped: "דולג",
};
// a verdict word from the checks ("pass" / "warn" / "fail") in Hebrew
export const verdictHe = (v?: string | null) => (v ? STATUS_HE[v] || v : "—");

export const fmt = (t?: number | null) => (t == null ? "—" : `${Number(t).toFixed(2)}`);
export const when = (ts?: number | null) => (ts ? new Date(ts * 1000).toLocaleString("he-IL") : "—");
