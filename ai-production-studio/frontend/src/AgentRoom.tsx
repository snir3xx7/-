import React, { Suspense, useState } from "react";
import StudioRoom from "./StudioRoom";

// The virtual studio: the real 3D room (three.js, loaded only when shown) or, without WebGL or by choice,
// the flat drawing. Both read the same activity.
const Room3D = React.lazy(() => import("./StudioRoom3D"));

function webglOk(): boolean {
  try {
    return !!(window.WebGL2RenderingContext && document.createElement("canvas").getContext("webgl2"));
  } catch {
    return false;
  }
}

export default function AgentRoom(props: { pid: string; compact?: boolean; noHead?: boolean }) {
  const can = webglOk();
  const [flat, setFlat] = useState(() => !can || localStorage.getItem("studio.room.flat") === "1");
  const pick = (f: boolean) => { localStorage.setItem("studio.room.flat", f ? "1" : "0"); setFlat(f); };
  return (
    <div>
      {can && (
        <div className="row" style={{ justifyContent: "flex-end", marginTop: 4 }}>
          <button className="small ghost" onClick={() => pick(!flat)}>{flat ? "🧊 תלת־ממד" : "✏️ תצוגה שטוחה"}</button>
        </div>
      )}
      {flat ? <StudioRoom {...props} /> : (
        <Suspense fallback={<div className="muted">טוען את האולפן…</div>}>
          <Room3D {...props} onFail={() => setFlat(true)} />
        </Suspense>
      )}
    </div>
  );
}
