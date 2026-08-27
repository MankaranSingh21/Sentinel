import { sites } from "../data/report";

export default function Footer() {
  return (
    <footer>
      <div className="wrap">
        <h3>Footage sources &amp; licences</h3>
        <div className="srcs">
          {sites.map((s) => (
            <div className="src" key={s.key}>
              <b>
                {s.label} — {s.city}
              </b>
              {s.author}
              <br />
              <span className="lic">{s.licence}</span>
              <br />
              <a href={s.url} target="_blank" rel="noopener noreferrer">
                Wikimedia Commons
              </a>
            </div>
          ))}
        </div>
        <h3>Method</h3>
        <p className="fine">
          YOLOv8n on pretrained COCO weights, ByteTrack via the <code>supervision</code> library,
          CPU inference throughout — no GPU was used at any point. Clips were transcoded to 25&nbsp;fps
          H.264 before processing; no other pre-processing was applied. Every figure on this site is
          read directly from the run logs by a build script rather than transcribed by hand.
          Annotated video shown here is a derivative of the source clips and carries the same licence
          as the original; the CC BY-SA clips are shared alike.{" "}
          <a href="https://github.com/MankaranSingh21/Sentinel" target="_blank" rel="noopener noreferrer">
            Source on GitHub
          </a>
          .
        </p>
      </div>
    </footer>
  );
}
