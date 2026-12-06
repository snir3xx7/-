import React from "react";
import { api, when } from "../api";
import { Approvals, JobsTable } from "../tabs/Production";
import { Badge, Empty, usePoll } from "../ui";

export default function StatusPage() {
  const [data, reload] = usePoll(() => api.get("/api/status"), 2500, []);
  const [jobs, reloadJobs] = usePoll(() => api.get("/api/jobs"), 2500, []);
  if (!data) return <div className="muted">טוען…</div>;
  const running = (jobs?.jobs || []).filter((j: any) => j.status === "running");
  const failed = (jobs?.jobs || []).filter((j: any) => j.status === "failed");
  return (
    <div className="col">
      <h2>מצב הפקה</h2>
      {jobs?.paused && <div className="blocker"><b>התור מושהה</b> — המשך מלשונית ״תור עבודה״ בפרויקט.</div>}
      <Approvals onDone={reload} />
      <div className="grid2">
        <div className="panel">
          <h3>מי עובד עכשיו</h3>
          {running.length === 0 ? <div className="muted">אף עבודה לא רצה.</div> : <JobsTable jobs={running} reload={reloadJobs} />}
        </div>
        <div className="panel">
          <h3>מה נכשל</h3>
          {failed.length === 0 ? <div className="muted">אין כשלים.</div> : <JobsTable jobs={failed} reload={reloadJobs} />}
        </div>
      </div>
      {data.length === 0 && <Empty>אין פרויקטים.</Empty>}
      {data.map((p: any) => (
        <div key={p.id} className="panel">
          <div className="row">
            <h3 className="grow"><a href={`#/p/${p.id}/production`}>{p.name}</a></h3>
            {p.production?.stage && <Badge s={p.production.active ? "active" : p.production.stage === "delivered" ? "done" : "pending"} />}
            <span className="muted">בתור: {p.queued} · הסתיימו: {p.done} · נכשלו: {p.failed.length} · ממתינים לאישור: {p.pending_approvals.length}</span>
          </div>
          {p.production?.steps && (
            <div className="steps">
              {p.production.steps.map((s: any) => (
                <div key={s.key} className={`step ${s.status}`}>{s.label}{s.detail && s.status !== "done" ? ` — ${s.detail}` : ""}</div>
              ))}
            </div>
          )}
          {p.production?.halted && <div className="blocker">{p.production.halted}</div>}
          {p.recent_outputs?.length > 0 && (
            <div className="muted">מה התקבל: {p.recent_outputs.map((e: any) => `${e.label_he || e.kind} (${when(e.created)})`).join(" · ")}</div>
          )}
        </div>
      ))}
    </div>
  );
}
