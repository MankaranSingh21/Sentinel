import { Link } from "react-router-dom";
import type { Site } from "../types";
import { mediaFor } from "../data/report";

export default function ClipCard({ site }: { site: Site }) {
  const solved = site.calibration?.solved === true;
  const { video } = mediaFor(site.key);
  return (
    <Link className="card" to={`/clips/${site.key}`}>
      <video src={video} muted loop autoPlay playsInline preload="metadata" />
      <div className="card-b">
        <div className="card-n">
          {site.cam} · {site.city}
        </div>
        <h3>{site.label}</h3>
        <p>{site.note}</p>
        <span className={`badge ${solved ? "b-ok" : "b-no"}`}>
          {solved ? "SELF-CALIBRATED" : "CALIBRATION REFUSED"}
        </span>
        <div className="card-m">
          <div>
            <span className="mv">{site.duration_s}s</span>
            <span className="mk">Footage</span>
          </div>
          <div>
            <span className="mv">
              {site.mean_counts.vehicle} / {site.mean_counts.pedestrian}
            </span>
            <span className="mk">Veh / ped</span>
          </div>
          <div>
            <span className="mv">{site.events.final}</span>
            <span className="mk">Conflicts</span>
          </div>
        </div>
        <div className="card-go">Open clip report →</div>
      </div>
    </Link>
  );
}
