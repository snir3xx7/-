import React, { Suspense, useState } from "react";
import StudioRoom from "./StudioRoom";

// The virtual studio: the real 3D room (three.js, loaded only when shown) or, without WebGL or by choice,
// the flat drawing. Both read the same activity.
const Room3D = React.lazy(() => import("./StudioRoom3D"));

// checked once per page: each check opens a WebGL context, and a browser keeps only ~16 of them,
// so checking on every render would end up switching off the room itself
let webglCache: boolean | null = null;
function webglOk(): boolean {
  if (webglCache !== null) return webglCache;
  try {
    const gl = window.WebGL2RenderingContext ? document.createElement("canvas").getContext("webgl2") : null;
    webglCache = !!gl;
    (gl?.getExtension("WEBGL_lose_context") as any)?.loseContext();
  } catch {
    webglCache = false;
  }
  return webglCache;
}

export default function AgentRoom(props: { pid: string; compact?: boolean; noHead?: boolean }) {
  const [can] = useState(webglOk);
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
