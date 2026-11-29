import type { ComponentType } from "react";
import { Link } from "react-router-dom";
import { report, sites, siteByKey, pctDrop, REJECTION_LABEL } from "../data/report";
import ClipCard from "../components/ClipCard";
import ConflictMap from "../components/ConflictMap";
import CalibrationRows from "../components/Calibration";
import { BarChart, type BarRow } from "../components/Charts";

/* Chapter bodies. Kept in one module because they are prose, not
   components with independent lifecycles — splitting them into seven
   files would scatter the argument without buying anything. */

function Surrogate() {
  const rows: [string, number, string, string][] = [
    ["Fatal collision", 1, "#FF4D6A", "Years of data before a pattern is visible"],
    ["Injury collision", 12, "#FF8A5B", "Still too rare to steer spending by"],
    ["Damage-only", 60, "#FFA62B", "Under-reported almost everywhere"],
    ["Near-miss conflict", 100, "#B5E853", "Happens continuously — and is measurable today"],
  ];
  return (
    <>
      <p className="lede">
        A junction may wait years to accumulate enough collisions to prove it is dangerous. By then
        the proof has cost somebody their life. Conflicts happen constantly, and they precede the
        same failures.
      </p>
      <div className="pyr">
        {rows.map(([name, w, c, note]) => (
          <div className="pyr-r" key={name}>
            <div className="pyr-name">{name}</div>
            <div className="pyr-track">
              <i style={{ width: `${w}%`, background: c }} />
            </div>
            <div className="pyr-note">{note}</div>
          </div>
        ))}
      </div>
      <p className="cap">
        The traffic-conflict technique — using near-misses as a surrogate for collisions — is
        established road-safety practice, not something this project invented. What has kept it out
        of routine use is cost: it traditionally needs trained observers at the kerb, or an
        instrumented site. Doing it from cameras a city already owns is the part that is new.
      </p>
      <div className="call">
        <span className="tag">The proposition</span>
        <p>
          Rank every junction in a city by <b>how close its road users come to each other</b>, using
          the CCTV already on the poles — then say what to change, and by how much it should help.
        </p>
      </div>
    </>
  );
}

function Scale() {
  const rows: BarRow[] = [...sites]
    .sort((a, b) => b.rate_per_min.baseline - a.rate_per_min.baseline)
    .map((s) => ({
      label: s.label,
      value: s.rate_per_min.baseline,
      display:
        s.rate_per_min.baseline === 0
          ? "0 — nothing flagged at all"
          : `${s.rate_per_min.baseline.toFixed(0)} / min`,
      color: s.rate_per_min.baseline === 0 ? "#616D7D" : "#FF4D6A",
      faded: s.rate_per_min.baseline === 0,
      sub: `${s.mean_counts.pedestrian} ped · ${s.mean_counts.vehicle} veh avg`,
    }));
  const hi = rows[0];
  const lo = rows[rows.length - 1];

  return (
    <>
      <p className="lede">
        The pipeline flags a conflict when two road users come within <b>80&nbsp;pixels</b> of each
        other. Run unchanged across four cameras, that single number produced a flood on one and
        total silence on another.
      </p>
      <div className="chart">
        <BarChart rows={rows} />
      </div>
      <p className="cap">
        Baseline conflicts per minute at an identical 80&nbsp;px threshold. {hi.label} produced{" "}
        {hi.value.toFixed(0)} per minute — roughly one every {(60 / hi.value).toFixed(1)} seconds,
        which no real junction sustains. {lo.label}, a scramble crossing carrying some of the
        densest pedestrian traffic on earth, produced none.
      </p>
      <div className="call">
        <span className="tag">Why this happens</span>
        <p>
          Pixels are not metres. In a street-level view a person fills a third of the frame, so
          80&nbsp;px is well under a metre and everything trips the threshold. In an elevated wide
          view the same person is 40&nbsp;px tall, so <b>80&nbsp;px is most of a bus length</b> — and
          nothing ever trips it. The threshold was never measuring danger. It was measuring how far
          away the camera was mounted.
        </p>
      </div>
      <h2>Per camera</h2>
      <div className="grid2">
        {sites.map((s) => (
          <ClipCard key={s.key} site={s} />
        ))}
      </div>
    </>
  );
}

function CalibrationChapter() {
  return (
    <>
      <p className="lede">
        No survey, no checkerboard, no site visit. The system recovers the road plane from the people
        already walking through the shot, using two facts about human beings that hold up almost
        everywhere.
      </p>
      <div className="grid3">
        <div className="card">
          <div className="card-b">
            <div className="card-n">PRIOR ONE</div>
            <h3>Adults are about 1.7 m tall</h3>
            <p>
              For a camera looking at a flat road, a person&rsquo;s height in pixels falls off
              linearly with the row their feet are on, reaching zero at the horizon. Regress height
              against foot position across many pedestrians and both the horizon line and the
              camera&rsquo;s mounting height drop out — neither known in advance.
            </p>
          </div>
        </div>
        <div className="card">
          <div className="card-b">
            <div className="card-n">PRIOR TWO</div>
            <h3>People walk at about 1.35 m/s</h3>
            <p>
              Camera height alone fixes sideways distance but not depth, which also needs the lens.
              So the system finds the focal length that makes the crowd&rsquo;s median walking pace
              come out right. The last unknown is solved by watching people walk.
            </p>
          </div>
        </div>
        <div className="card">
          <div className="card-b">
            <div className="card-n">RESULT</div>
            <h3>Thresholds in metres, not pixels</h3>
            <p>
              Once the ground plane is known, &ldquo;2.5 metres and 1.5 seconds&rdquo; means the same
              thing on every camera in the network. One setting, set once, transfers to cameras
              nobody has visited.
            </p>
          </div>
        </div>
      </div>

      <h2>What it recovered, per camera</h2>
      <div className="grid2">
        {sites.map((s) => (
          <Link className="card" key={s.key} to={`/clips/${s.key}`}>
            <div className="card-b">
              <h3>{s.label}</h3>
              <CalibrationRows site={s} />
              <div className="card-go">Open clip report →</div>
            </div>
          </Link>
        ))}
      </div>
      <p className="cap">
        Recovered from the footage alone. The Yonge &amp; Dundas camera resolves to 1.7&nbsp;m —
        chest height, consistent with the handheld shot it is. Shibuya resolves to 12&nbsp;m,
        consistent with a view from several floors up. Nobody told the system either of those.
      </p>
    </>
  );
}

function FalsePositives() {
  const s = siteByKey("yongedundas")!;
  const rows: BarRow[] = Object.entries(s.rejections)
    .sort((a, b) => b[1] - a[1])
    .map(([k, v]) => ({
      label: REJECTION_LABEL[k] ?? k,
      value: v,
      display: v.toLocaleString(),
      color:
        k === "vehicle_stationary" ? "#FF4D6A" : k === "not_approaching" ? "#FFA62B" : "#31404F",
    }));
  const total = rows.reduce((a, r) => a + r.value, 0);
  const stationary = s.rejections.vehicle_stationary ?? 0;

  return (
    <>
      <p className="lede">
        Calibration fixes scale. It does not fix the fact that some geometrically valid conflicts are
        physically impossible. Each class below was found by reading the real logs, and each is
        removed by a rule rather than by tightening a threshold — so genuine conflicts survive.
      </p>
      <div className="chart">
        <BarChart rows={rows} padL={250} height={250} />
      </div>
      <p className="cap">
        Candidate pairs rejected at {s.label}, by reason — {total.toLocaleString()} in total across{" "}
        {s.duration_s}s. The stationary-vehicle rule alone accounted for{" "}
        {stationary.toLocaleString()} of them, {((stationary / total) * 100).toFixed(0)}% of
        everything considered. Every one would have been a logged conflict without it.
      </p>

      <div className="finds" style={{ marginTop: 26 }}>
        <div className="find critical">
          <div className="find-h">
            <span className="find-sev">LARGEST CLASS</span>
            <span className="find-code">GATE-01 · min_vehicle_speed_px</span>
          </div>
          <h4>A pedestrian walking past traffic stopped at a red light reads as a collision course</h4>
          <ul>
            <li>relative velocity is non-zero, so time-to-collision is finite and small</li>
            <li>the vehicle physically cannot move — it is in a queue</li>
          </ul>
          <div className="rec">
            <b>Rule</b>
            Require the vehicle itself to be moving before the pair can be a conflict. On the Toronto
            camera this alone accounted for roughly half of all candidate pairs considered.
          </div>
        </div>
        <div className="find major">
          <div className="find-h">
            <span className="find-sev">NOT ACTIVE</span>
            <span className="find-code">GATE-02 · scope_zones</span>
          </div>
          <h4>
            A pedestrian on a distant footpath is metres from a vehicle in pixels, and tens of metres
            away in reality
          </h4>
          <ul>
            <li>perspective compresses the far field to a few dozen pixels</li>
          </ul>
          <div className="rec">
            <b>Rule</b>
            Assess conflicts only inside the calibrated zone where the ground plane is trustworthy.
            The zone polygons already existed for density counting; this reuses them.{" "}
            <b style={{ color: "var(--crit)" }}>
              This gate contributed nothing to the result shown here:
            </b>{" "}
            no zones were defined for these four cameras, so there was nothing to scope to. It is
            implemented and covered by tests, but zone polygons are specific to one mounting
            position and cannot ship as defaults.
          </div>
        </div>
        <div className="find advisory">
          <div className="find-h">
            <span className="find-sev">NARROW</span>
            <span className="find-code">GATE-03 · require_approach</span>
          </div>
          <h4>
            Detector jitter manufactures closing speed between two objects that are not actually
            approaching
          </h4>
          <ul>
            <li>a box wobbling a few pixels per frame is indistinguishable from motion</li>
          </ul>
          <div className="rec">
            <b>Rule</b>
            Require the gap to be genuinely smaller than it was a few frames ago, not merely to be
            shrinking this instant.{" "}
            <b style={{ color: "var(--accent)" }}>Narrower than it first appears:</b> for two tracks
            of equal age with no frame gaps, a positive closing speed already implies the gap
            shrank, so the gate cannot reject anything. It only bites when the pair is smoothed over
            different baselines — different track ages, or a dropped detection.
          </div>
        </div>
      </div>
    </>
  );
}

function Results() {
  const t = report.totals;
  return (
    <>
      <p className="lede">
        Across all four cameras the three rules and the metric threshold together took the flagged
        count from <b>{t.baseline}</b> to <b>{t.final}</b> — a{" "}
        <b>{pctDrop(t.final, t.baseline)}% reduction</b> — without tightening the distance or TTC
        thresholds at all. Nothing was traded away by making the system less sensitive; the removed
        events were categorically impossible.
      </p>
      <div className="tw">
        <table>
          <thead>
            <tr>
              <th>Site</th>
              <th>Footage</th>
              <th>Baseline</th>
              <th>+ gates</th>
              <th>+ calibration</th>
              <th>Change</th>
            </tr>
          </thead>
          <tbody>
            {sites.map((s) => {
              const b = s.events.baseline;
              const f = s.events.final;
              const change = b === 0 ? "—" : b === f ? "no change" : `−${pctDrop(f, b)}%`;
              return (
                <tr key={s.key}>
                  <td>
                    <Link to={`/clips/${s.key}`}>{s.label}</Link>
                  </td>
                  <td className="n dim">{s.duration_s}s</td>
                  <td className="n">{b}</td>
                  <td className="n">{s.events.gates}</td>
                  <td className="n">{f}</td>
                  <td className="n" style={{ color: b && f < b ? "#35D08A" : undefined }}>
                    {change}
                  </td>
                </tr>
              );
            })}
            <tr className="tot">
              <td>All sites</td>
              <td className="n">{Math.round(report.total_duration_s)}s</td>
              <td className="n">{t.baseline}</td>
              <td className="n">{t.gates}</td>
              <td className="n">{t.final}</td>
              <td className="n" style={{ color: "#35D08A" }}>
                −{pctDrop(t.final, t.baseline)}%
              </td>
            </tr>
          </tbody>
        </table>
      </div>
      <p className="cap">
        Baseline is the pipeline as it stood: 80&nbsp;px, 1.5&nbsp;s, no gates. The final column adds
        the three rules and the self-calibrated metric threshold of 2.5&nbsp;m. Gangtok is unchanged
        between the last two columns because the system refused to calibrate it.
      </p>
      <div className="call">
        <span className="tag">Read this honestly</span>
        <p>
          A {pctDrop(t.final, t.baseline)}% cut is real, but the remaining rate is{" "}
          <b>still far above what a real junction produces</b>. The analysis module continues to flag
          three of four sites as implausible, and those findings are published rather than tuned
          away. This is a large improvement, not a finished detector.
        </p>
      </div>
    </>
  );
}

function IndexChapter() {
  const rows: BarRow[] = sites
    .filter((s) => s.cri != null)
    .sort((a, b) => (b.cri ?? 0) - (a.cri ?? 0))
    .map((s) => {
      const ok = s.calibration?.solved === true;
      const cri = s.cri ?? 0;
      return {
        label: s.label,
        value: cri,
        display: cri.toFixed(1) + (ok ? "" : "  (not comparable)"),
        color: ok ? (cri > 50 ? "#FF4D6A" : cri > 10 ? "#FFA62B" : "#35D08A") : "#3A4553",
        faded: !ok,
        sub: `${s.events.final} conflicts / ${Math.round(s.exposure_pair_seconds)} pair-s`,
      };
    });

  return (
    <>
      <p className="lede">
        Raw conflict counts rank busy junctions above dangerous ones. Dividing by <b>exposure</b> —
        how much vehicle and pedestrian co-presence there was to begin with — gives a rate that
        compares sites of different sizes fairly.
      </p>
      <div className="call">
        <span className="tag">Conflict Rate Index</span>
        <p>
          Conflicts per <b>1000 pair-seconds</b> of vehicle&ndash;pedestrian co-presence. One vehicle
          sharing a scene with one pedestrian for one second is one pair-second. A site with twice
          the traffic must produce twice the conflicts to score the same.
        </p>
      </div>
      <div className="chart">
        <BarChart rows={rows} height={220} />
      </div>
      <p className="cap">
        Conflicts per 1000 pair-seconds of exposure. <b>Gangtok scores highest but is greyed out and
        excluded from the ranking</b> — its camera never calibrated, so its index is in pixel units
        and cannot be compared with the others. Reporting it as the most dangerous site would be the
        exact error this metric exists to prevent.
      </p>

      <h2>Where the conflicts actually happened</h2>
      <div className="grid2">
        {sites
          .filter((s) => s.conflict_points.length > 0)
          .map((s) => (
            <Link key={s.key} to={`/clips/${s.key}`} style={{ textDecoration: "none" }}>
              <ConflictMap site={s} />
            </Link>
          ))}
      </div>
      <p className="cap">
        Each mark is one logged conflict, at the position of the pedestrian or cyclist involved, over
        a real frame from that camera. Clustering is the point: a diffuse scatter is a tuning
        problem, a tight cluster is a location that needs an engineer.
      </p>
    </>
  );
}

function Limits() {
  const g = siteByKey("gangtok")!;
  const s = siteByKey("shibuya")!;
  return (
    <>
      <p className="lede">
        Stated plainly, because a safety tool that hides its failure modes is worse than no tool.
      </p>
      <div className="finds">
        <div className="find critical">
          <div className="find-h">
            <span className="find-sev">OPEN</span>
            <span className="find-code">LIMIT-01</span>
            <Link className="find-site" to="/clips/gangtok">
              {g.label}
            </Link>
          </div>
          <h4>Calibration refuses hilly ground, and it should</h4>
          <ul>
            <li>height-vs-row fit R² = 0.00 (gate requires 0.35)</li>
            <li>{g.mean_counts.pedestrian} pedestrians in frame on average</li>
            <li>falls back to pixel mode: {g.events.final} conflicts, not comparable</li>
          </ul>
          <div className="rec">
            <b>Why this is the right behaviour</b>
            The method assumes a flat road. A hill breaks that assumption, the height-versus-row fit
            collapses, and the confidence gate rejects it rather than quietly returning a wrong
            ground plane. A sloped-plane fit is the next piece of work.
          </div>
        </div>

        <div className="find major">
          <div className="find-h">
            <span className="find-sev">OPEN</span>
            <span className="find-code">LIMIT-02</span>
            <Link className="find-site" to="/clips/shibuya">
              {s.label}
            </Link>
          </div>
          <h4>Zero conflicts is not the same as a safe junction</h4>
          <ul>
            <li>{s.duration_s}s of the busiest crossing in the world</li>
            <li>only {s.mean_counts.vehicle} vehicles detected per frame on average</li>
            <li>{Math.round(s.exposure_pair_seconds)} pair-seconds of exposure recorded</li>
            <li>0 conflicts at both pixel and metric thresholds</li>
          </ul>
          <div className="rec">
            <b>Diagnosis</b>
            Detection recall, not conflict logic, is the binding constraint on a low-resolution night
            view. A site that cannot be measured must be reported as unmeasured, never as safe. A
            larger detector variant is the obvious remedy.
          </div>
        </div>

        <div className="find advisory">
          <div className="find-h">
            <span className="find-sev">OPEN</span>
            <span className="find-code">LIMIT-03</span>
            <span className="find-site">All sites</span>
          </div>
          <h4>Nothing here has been validated against a human observer</h4>
          <ul>
            <li>no ground-truth conflict labelling exists for these clips</li>
            <li>precision and recall are therefore unknown</li>
            <li>
              event counts fell by {pctDrop(report.totals.final, report.totals.baseline)}%, but how
              many were true positives is unmeasured
            </li>
          </ul>
          <div className="rec">
            <b>Next</b>
            Hand-label conflicts in one clip and measure precision and recall against it. Until that
            exists, every count on this site should be read as a candidate list for review, not a
            safety statistic.
          </div>
        </div>
      </div>
    </>
  );
}

export const CHAPTER_BODIES: Record<string, ComponentType> = {
  surrogate: Surrogate,
  scale: Scale,
  calibration: CalibrationChapter,
  "false-positives": FalsePositives,
  results: Results,
  index: IndexChapter,
  limits: Limits,
};
