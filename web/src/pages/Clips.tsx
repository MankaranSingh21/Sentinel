import { sites } from "../data/report";
import ClipCard from "../components/ClipCard";
import Crumb from "../components/Crumb";

export default function Clips() {
  return (
    <>
      <Crumb parts={[{ t: "Overview", to: "/" }, { t: "Clips" }]} />
      <h1>Four cameras, deliberately nothing alike</h1>
      <p className="lede">
        Every clip is openly licensed real street footage, processed by the same pipeline with the
        same configuration. The video on each page is the pipeline&rsquo;s own annotated output —
        every box, identity and conflict line was drawn by the system.
      </p>
      <div className="grid2">
        {sites.map((s) => (
          <ClipCard key={s.key} site={s} />
        ))}
      </div>
    </>
  );
}
