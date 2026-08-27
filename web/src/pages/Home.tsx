import { Link } from "react-router-dom";
import { report, sites, CHAPTERS, pctDrop } from "../data/report";
import ClipCard from "../components/ClipCard";
import FigStrip from "../components/FigStrip";

export default function Home() {
  const t = report.totals;
  const calibrated = sites.filter((s) => s.calibration?.solved).length;

  return (
    <>
      <h1 className="big">
        Find the dangerous junction <em>before</em> the crash finds it.
      </h1>
      <p className="lede">
        We ran the pipeline over <b>{Math.round(report.total_duration_s)} seconds of real street
        footage</b> from four cities on four different camera geometries. It found the flaw that
        stops conflict detection working anywhere but the camera it was tuned on — and the fix turns
        out to be the product.
      </p>

      <FigStrip
        figs={[
          { v: Math.round(report.total_duration_s), unit: "s", k: "Street footage" },
          { v: report.total_frames.toLocaleString(), k: "Frames analysed" },
          { v: t.baseline, k: "Conflicts, baseline" },
          { v: t.final, k: "After the fix" },
          { v: pctDrop(t.final, t.baseline), unit: "%", k: "False positives cut" },
          { v: `${calibrated}/4`, k: "Cameras self-calibrated" },
        ]}
      />

      <div className="call">
        <span className="tag">The proposition</span>
        <p>
          Rank every junction in a city by <b>how close its road users come to each other</b>, using
          the CCTV already on the poles — then say what to change, and by how much it should help.
        </p>
      </div>

      <div className="console-cta">
        <div>
          <h3>See it running live</h3>
          <p>
            The operations console runs the same conflict algorithm on a simulated junction, with
            threshold sliders you can drag to watch false positives appear and vanish.
          </p>
        </div>
        <a className="btn" href="/console.html" target="_blank" rel="noopener">
          Open console ↗
        </a>
      </div>

      <h2>The four cameras</h2>
      <div className="grid2">
        {sites.map((s) => (
          <ClipCard key={s.key} site={s} />
        ))}
      </div>

      <h2>The analysis</h2>
      <div className="grid3">
        {CHAPTERS.map((c) => (
          <Link className="card" key={c.slug} to={`/analysis/${c.slug}`}>
            <div className="card-b">
              <div className="card-n">{c.n}</div>
              <h3>{c.title}</h3>
              <p>{c.blurb}</p>
              <div className="card-go">Read →</div>
            </div>
          </Link>
        ))}
      </div>
    </>
  );
}
