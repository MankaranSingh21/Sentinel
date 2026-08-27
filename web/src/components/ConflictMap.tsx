import type { Site } from "../types";
import { CAT_COLOR, frameSize, mediaFor } from "../data/report";

/** Every logged conflict plotted at the position of the vulnerable road user
 *  involved, over a real frame from that camera. Clustering is the signal:
 *  a diffuse scatter is a tuning problem, a tight cluster is a location. */
export default function ConflictMap({ site }: { site: Site }) {
  const pts = site.conflict_points ?? [];
  if (!pts.length) return null;
  const { w, h } = frameSize(site.key);
  const { still } = mediaFor(site.key);

  return (
    <div className="map">
      <div className="map-c">
        <img src={still} alt={`Reference frame from ${site.label}`} loading="lazy" />
        <svg viewBox="0 0 100 100" preserveAspectRatio="none" aria-hidden="true">
          {pts.map((p, i) => {
            const c = CAT_COLOR[p.cat] ?? "#FFA62B";
            return (
              <circle
                key={i}
                cx={`${((p.x / w) * 100).toFixed(2)}%`}
                cy={`${((p.y / h) * 100).toFixed(2)}%`}
                r={p.ttc < 0.5 ? 7 : 5}
                fill={c}
                fillOpacity={0.16}
                stroke={c}
                strokeOpacity={0.85}
                strokeWidth={1.3}
              />
            );
          })}
        </svg>
      </div>
      <div className="map-l">
        <span>{site.label}</span>
        <span>
          <b>{pts.length}</b> conflicts plotted
        </span>
      </div>
    </div>
  );
}
