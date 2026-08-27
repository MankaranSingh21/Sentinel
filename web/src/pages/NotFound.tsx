import { Link } from "react-router-dom";

export default function NotFound() {
  return (
    <>
      <h1>That page does not exist</h1>
      <p className="lede">The link may be stale.</p>
      <div className="grid3">
        {[
          { to: "/", t: "Overview" },
          { to: "/clips", t: "Clips" },
          { to: "/analysis", t: "Analysis" },
        ].map((l) => (
          <Link className="card" key={l.to} to={l.to}>
            <div className="card-b">
              <h3>{l.t}</h3>
              <div className="card-go">Go →</div>
            </div>
          </Link>
        ))}
      </div>
    </>
  );
}
