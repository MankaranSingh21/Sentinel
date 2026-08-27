import { useParams } from "react-router-dom";
import {
  sites,
  siteByKey,
  mediaFor,
  pctDrop,
  REJECTION_LABEL,
} from "../data/report";
import Crumb from "../components/Crumb";
import FigStrip from "../components/FigStrip";
import Pager from "../components/Pager";
import ConflictMap from "../components/ConflictMap";
import FindingCard from "../components/FindingCard";
import CalibrationRows from "../components/Calibration";
import { AreaChart, BarChart, EventStrip, Histogram, type BarRow } from "../components/Charts";
import NotFound from "./NotFound";

export default function ClipDetail() {
  const { key } = useParams();
  const site = siteByKey(key);
  if (!site) return <NotFound />;

  const i = sites.indexOf(site);
  const prev = sites[i - 1];
  const next = sites[i + 1];
  const cal = site.calibration;
  const solved = cal?.solved === true;
  const { video } = mediaFor(site.key);
  const cut = site.events.baseline ? pctDrop(site.events.final, site.events.baseline) : null;

  const meta: [string, string][] = [
    ["camera", site.cam],
    ["location", site.city],
    ["footage", `${site.duration_s}s · ${site.frames} frames`],
    ["mean vehicles", String(site.mean_counts.vehicle)],
    ["mean pedestrians", String(site.mean_counts.pedestrian)],
    ["mean cyclists", String(site.mean_counts.cyclist)],
    ["exposure", `${Math.round(site.exposure_pair_seconds)} pair-s`],
    ["source", site.author],
    ["licence", site.licence],
  ];

  const rejRows: BarRow[] = Object.entries(site.rejections ?? {})
    .sort((a, b) => b[1] - a[1])
    .map(([k, v]) => ({
      label: REJECTION_LABEL[k] ?? k,
      value: v,
      display: v.toLocaleString(),
      color: k === "vehicle_stationary" ? "#FF4D6A" : "#31404F",
    }));

  return (
    <>
      <Crumb
        parts={[{ t: "Overview", to: "/" }, { t: "Clips", to: "/clips" }, { t: site.label }]}
      />
      <h1>{site.label}</h1>
      <p className="lede">{site.note}</p>

      <div className="clip-hero">
        <video
          src={video}
          muted
          loop
          autoPlay
          playsInline
          controls
          aria-label={`Annotated pipeline output, ${site.label}`}
        />
        <div className="clip-meta">
          {meta.map(([k, v]) => (
            <div className="row" key={k}>
              <span>{k}</span>
              <span>{v}</span>
            </div>
          ))}
        </div>
      </div>

      <FigStrip
        figs={[
          { v: site.events.baseline, k: "Baseline conflicts" },
          { v: site.events.gates, k: "After gates" },
          { v: site.events.final, k: "Final" },
          { v: cut === null ? "—" : cut, unit: cut === null ? "" : "%", k: "Reduction" },
          { v: site.cri != null ? site.cri.toFixed(1) : "—", k: "Conflict rate index" },
          {
            v: site.ttc_median != null ? site.ttc_median.toFixed(2) : "—",
            unit: site.ttc_median != null ? "s" : "",
            k: "Median TTC",
          },
        ]}
      />

      <h2>Calibration</h2>
      <div className="grid2">
        <div className="card">
          <div className="card-b">
            <CalibrationRows site={site} />
          </div>
        </div>
        <div className="card">
          <div className="card-b">
            <p style={{ margin: 0 }}>
              {solved && cal?.solved ? (
                <>
                  The ground plane was recovered from <b>{cal.people} independent pedestrians</b> at
                  frame {cal.frame}, giving a camera height of <b>{cal.camera_height_m} m</b>. From
                  that point the clip was assessed in metres rather than pixels.
                </>
              ) : (
                <>
                  Calibration was <b>refused</b> on this camera. The height-versus-row fit did not
                  meet the confidence gate, so the system fell back to pixel mode rather than
                  returning a ground plane it could not stand behind. This site is excluded from
                  cross-site ranking.
                </>
              )}
            </p>
          </div>
        </div>
      </div>

      <h2>Traffic over time</h2>
      <div className="chart">
        <AreaChart series={site.series} />
        <div className="legend">
          <span>
            <i style={{ background: "#4CC9F0" }} />
            Vehicle
          </span>
          <span>
            <i style={{ background: "#B5E853" }} />
            Pedestrian
          </span>
          <span>
            <i style={{ background: "#C77DFF" }} />
            Cyclist
          </span>
        </div>
      </div>
      <p className="cap">Detections per frame across the clip, stacked.</p>

      {site.event_times.length > 0 && (
        <>
          <h2>When conflicts fired</h2>
          <div className="chart">
            <EventStrip times={site.event_times} duration={site.duration_s} />
          </div>
          <p className="cap">
            Each mark is one logged conflict at its position in the clip. {site.events.final} events
            across {site.distinct_pairs} distinct road-user pairs ({site.repeat_ratio} events per
            pair).
          </p>

          <h2>Severity distribution</h2>
          <div className="chart">
            <Histogram values={site.ttc_all} cap={1.5} />
          </div>
          <p className="cap">
            Time-to-collision at the moment each conflict fired. Red is under 0.5&nbsp;s.{" "}
            {site.severe} of {site.events.final} events fall in that band.
          </p>
        </>
      )}

      {site.conflict_points.length > 0 && (
        <>
          <h2>Where they happened</h2>
          <ConflictMap site={site} />
          <p className="cap">
            Each mark is one logged conflict, at the position of the pedestrian or cyclist involved,
            over a real frame from this camera.
          </p>
        </>
      )}

      {rejRows.length > 0 && (
        <>
          <h2>Rejected candidate pairs</h2>
          <div className="chart">
            <BarChart rows={rejRows} padL={210} height={210} />
          </div>
          <p className="cap">
            Pairs the engine considered and discarded, by reason. These are the conflicts that would
            have been logged without the gates.
          </p>
        </>
      )}

      {site.findings.length > 0 && (
        <>
          <h2>Findings for this site</h2>
          <div className="finds">
            {site.findings.map((f) => (
              <FindingCard key={f.code} finding={f} />
            ))}
          </div>
        </>
      )}

      <h2>Source</h2>
      <div className="card">
        <div className="card-b">
          <p style={{ margin: 0 }}>
            <b>{site.author}</b> · {site.licence}
            <br />
            <a
              href={site.url}
              target="_blank"
              rel="noopener noreferrer"
              style={{ color: "var(--accent)", fontFamily: "var(--mono)", fontSize: 12 }}
            >
              View on Wikimedia Commons →
            </a>
          </p>
        </div>
      </div>

      <Pager
        prev={
          prev
            ? { to: `/clips/${prev.key}`, title: prev.label }
            : { to: "/clips", title: "All clips" }
        }
        next={
          next
            ? { to: `/clips/${next.key}`, title: next.label }
            : { to: "/analysis", title: "The analysis" }
        }
      />
    </>
  );
}
