import type { Site } from "../types";

/** The recovered ground plane, or the reason the system refused to return
 *  one. A refusal is a result, not an error — it keeps a bad plane from
 *  silently contaminating every distance downstream. */
export default function CalibrationRows({ site }: { site: Site }) {
  const c = site.calibration;

  if (!c || !c.solved) {
    return (
      <>
        <span className="badge b-no">CALIBRATION REFUSED</span>
        <div className="cal-rows">
          <div>
            <span>reason</span>
            <span>fit quality below gate</span>
          </div>
          <div>
            <span>fallback</span>
            <span>pixel mode</span>
          </div>
          <div>
            <span>cross-site ranking</span>
            <span>excluded</span>
          </div>
        </div>
      </>
    );
  }

  const rows: [string, string][] = [
    ["camera height", `${c.camera_height_m} m`],
    ["horizon row", `${Math.round(c.horizon_y)} px`],
    ["focal length", `${Math.round(c.focal_px)} px`],
    ["focal from", c.focal_source],
    ["people observed", String(c.people ?? "—")],
    ["fit R²", c.r2.toFixed(2)],
    ["solved at frame", String(c.frame ?? "—")],
  ];

  return (
    <>
      <span className="badge b-ok">{c.confidence.toUpperCase()} CONFIDENCE</span>
      <div className="cal-rows">
        {rows.map(([k, v]) => (
          <div key={k}>
            <span>{k}</span>
            <span>{v}</span>
          </div>
        ))}
      </div>
    </>
  );
}
