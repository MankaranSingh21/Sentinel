import { Link } from "react-router-dom";
import { sites } from "../data/report";
import Crumb from "../components/Crumb";

const STAGES: [string, string][] = [
  ["Detection", "YOLOv8n, pretrained COCO weights, conf 0.35"],
  ["Classification", "COCO classes mapped to vehicle / pedestrian / cyclist"],
  ["Tracking", "ByteTrack via supervision, buffer 30, match 0.80"],
  ["Zones", "Polygon ROIs, membership by ground-contact point"],
  ["Calibration", "Ground plane from pedestrian height and walking speed"],
  ["Conflicts", "Centroid distance, closing speed, TTC, per-pair cooldown"],
  ["Analysis", "Exposure normalisation, finding generation"],
  ["Compute", "CPU only, no GPU at any stage"],
];

export default function Method() {
  return (
    <>
      <Crumb parts={[{ t: "Overview", to: "/" }, { t: "Method" }]} />
      <h1>Method &amp; sources</h1>
      <p className="lede">
        Everything here is reproducible from the repository and four openly licensed clips. No
        proprietary data, no GPU, no manual measurement of any scene.
      </p>

      <h2>Pipeline</h2>
      <div className="tw">
        <table>
          <thead>
            <tr>
              <th>Stage</th>
              <th>Implementation</th>
            </tr>
          </thead>
          <tbody>
            {STAGES.map(([k, v]) => (
              <tr key={k}>
                <td>{k}</td>
                <td style={{ textAlign: "left" }} className="dim">
                  {v}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      <h2>Footage</h2>
      <div className="grid2">
        {sites.map((s) => (
          <Link className="card" key={s.key} to={`/clips/${s.key}`}>
            <div className="card-b">
              <h3>{s.label}</h3>
              <p>
                {s.city} · {s.author}
              </p>
              <span className="badge b-dim">{s.licence}</span>
              <div className="card-go">Open clip report →</div>
            </div>
          </Link>
        ))}
      </div>
      <p className="cap">
        All four clips come from Wikimedia Commons. Annotated derivatives shown on this site carry
        the same licence as their source; the CC BY-SA clips are shared alike.
      </p>
    </>
  );
}
