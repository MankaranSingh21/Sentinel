import { Link } from "react-router-dom";
import { CHAPTERS } from "../data/report";
import Crumb from "../components/Crumb";

export default function Analysis() {
  return (
    <>
      <Crumb parts={[{ t: "Overview", to: "/" }, { t: "Analysis" }]} />
      <h1>How a working pipeline turned out to be measuring the wrong thing</h1>
      <p className="lede">
        Seven chapters, in order. Each is backed by numbers read straight from the run logs,
        including the ones that are unflattering.
      </p>
      <div className="grid2">
        {CHAPTERS.map((c) => (
          <Link className="card" key={c.slug} to={`/analysis/${c.slug}`}>
            <div className="card-b">
              <div className="card-n">CHAPTER {c.n}</div>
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
