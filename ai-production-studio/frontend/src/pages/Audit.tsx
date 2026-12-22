import React from "react";
import { api, when } from "../api";
import { usePoll } from "../ui";

export default function Audit() {
  const [rows] = usePoll(() => api.get("/api/audit?limit=400"), 5000, []);
  return (
    <div className="panel">
      <h2>יומן פעולות כלים</h2>
      <p className="muted">מי הפעיל מה, מתי, עם אילו פרמטרים ומה התוצאה. מפתחות ופרטי גישה מוסתרים.</p>
      <table>
        <thead><tr><th>זמן</th><th>מי</th><th>פעולה</th><th>יעד</th><th>פרטים</th><th></th></tr></thead>
        <tbody>
          {(rows || []).map((r: any) => (
            <tr key={r.id}>
              <td className="muted">{when(r.ts)}</td>
              <td>{r.actor}</td>
              <td className="mono">{r.action}</td>
              <td className="mono" style={{ maxWidth: 200, overflow: "hidden" }}>{r.target}</td>
              <td className="mono ltr" style={{ maxWidth: 480, overflow: "hidden", fontSize: 11 }}>{typeof r.detail === "string" ? r.detail : JSON.stringify(r.detail)}</td>
              <td>{r.ok ? "✓" : "✗"}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
