import React, { useEffect, useRef, useState } from "react";
import { STATUS_HE } from "./api";

// Toast / status line
type Toast = { id: number; text: string; kind: "ok" | "err" };
let pushToast: (t: string, k?: "ok" | "err") => void = () => {};
export const toast = (t: string, k: "ok" | "err" = "ok") => pushToast(t, k);

export function Toasts() {
  const [items, setItems] = useState<Toast[]>([]);
  useEffect(() => {
    pushToast = (text, kind = "ok") => {
      const id = Date.now() + Math.random();
      setItems((x) => [...x, { id, text, kind }]);
      setTimeout(() => setItems((x) => x.filter((i) => i.id !== id)), kind === "err" ? 7000 : 3000);
    };
  }, []);
  return (
    <div className="toasts" role="status" aria-live="polite">
      {items.map((t) => (
        <div key={t.id} className={`toast ${t.kind}`}>
          {t.text}
        </div>
      ))}
    </div>
  );
}

export async function run<T>(p: Promise<T>, ok?: string): Promise<T | undefined> {
  try {
    const r = await p;
    if (ok) toast(ok);
    return r;
  } catch (e: any) {
    toast(e.message || String(e), "err");
    return undefined;
  }
}

// Inline-edit text that autosaves on blur (or after a pause while typing)
export function Editable(props: {
  value: string | number | null | undefined;
  onSave: (v: string) => Promise<any> | void;
  multiline?: boolean;
  placeholder?: string;
  disabled?: boolean;
  dir?: "rtl" | "ltr";
  label?: string;
  type?: string;
}) {
  const [v, setV] = useState(props.value == null ? "" : String(props.value));
  const [state, setState] = useState<"" | "saving" | "saved">("");
  const timer = useRef<any>(null);
  const last = useRef(String(props.value ?? ""));
  const focused = useRef(false);
  useEffect(() => {
    if (!focused.current) {
      setV(props.value == null ? "" : String(props.value));
      last.current = String(props.value ?? "");
    }
  }, [props.value]);
  const save = async (val: string) => {
    if (val === last.current) return;
    last.current = val;
    setState("saving");
    try {
      await props.onSave(val);
      setState("saved");
      setTimeout(() => setState(""), 1200);
    } catch (e: any) {
      toast(e.message, "err");
      setState("");
    }
  };
  const common = {
    value: v,
    placeholder: props.placeholder,
    disabled: props.disabled,
    dir: props.dir,
    "aria-label": props.label,
    onFocus: () => (focused.current = true),
    onChange: (e: any) => {
      setV(e.target.value);
      clearTimeout(timer.current);
      timer.current = setTimeout(() => save(e.target.value), 1500);
    },
    onBlur: (e: any) => {
      focused.current = false;
      clearTimeout(timer.current);
      save(e.target.value);
    },
  };
  return (
    <span className="editable">
      {props.multiline ? <textarea {...common} rows={4} /> : <input type={props.type || "text"} {...common} />}
      {state && <span className="savestate">{state === "saving" ? "שומר…" : "נשמר ✓"}</span>}
    </span>
  );
}

export function Select(props: {
  value: string;
  options: (string | { v: string; l: string })[];
  onChange: (v: string) => void;
  disabled?: boolean;
  label?: string;
}) {
  return (
    <select
      value={props.value ?? ""}
      disabled={props.disabled}
      aria-label={props.label}
      onChange={(e) => props.onChange(e.target.value)}
    >
      {props.options.map((o) =>
        typeof o === "string" ? (
          <option key={o} value={o}>
            {o}
          </option>
        ) : (
          <option key={o.v} value={o.v}>
            {o.l}
          </option>
        )
      )}
    </select>
  );
}

export function Badge({ s, kind }: { s: string; kind?: string }) {
  return <span className={`badge b-${kind || s}`}>{STATUS_HE[s] || s}</span>;
}

export function Modal(props: { title: string; onClose: () => void; children: React.ReactNode; wide?: boolean }) {
  useEffect(() => {
    const h = (e: KeyboardEvent) => e.key === "Escape" && props.onClose();
    window.addEventListener("keydown", h);
    return () => window.removeEventListener("keydown", h);
  }, []);
  return (
    <div className="modal-bg" onClick={props.onClose}>
      <div className={`modal ${props.wide ? "wide" : ""}`} role="dialog" aria-label={props.title} onClick={(e) => e.stopPropagation()}>
        <div className="modal-head">
          <h3>{props.title}</h3>
          <button className="ghost" onClick={props.onClose} aria-label="סגור">
            ✕
          </button>
        </div>
        {props.children}
      </div>
    </div>
  );
}

export function usePoll<T>(fn: () => Promise<T>, ms: number, deps: any[] = []): [T | undefined, () => void] {
  const [data, setData] = useState<T>();
  const alive = useRef(true);
  const tick = async () => {
    try {
      const d = await fn();
      if (alive.current) setData(d);
    } catch {
      /* shown elsewhere */
    }
  };
  useEffect(() => {
    alive.current = true;
    tick();
    const t = setInterval(tick, ms);
    return () => {
      alive.current = false;
      clearInterval(t);
    };
  }, deps);
  return [data, tick];
}

export function Empty({ children }: { children: React.ReactNode }) {
  return <div className="empty">{children}</div>;
}

export function Blocker({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <div className="blocker" role="note">
      <b>⛔ {title}</b>
      <div>{children}</div>
    </div>
  );
}
