import { Link } from "react-router-dom";
import type { Finding } from "../types";

export default function FindingCard({
  finding,
  siteLabel,
  siteKey,
}: {
  finding: Finding;
  siteLabel?: string;
  siteKey?: string;
}) {
  return (
    <div className={`find ${finding.severity}`}>
      <div className="find-h">
        <span className="find-sev">{finding.severity.toUpperCase()}</span>
        <span className="find-code">{finding.code}</span>
        {siteLabel && siteKey && (
          <Link className="find-site" to={`/clips/${siteKey}`}>
            {siteLabel}
          </Link>
        )}
      </div>
      <h4>{finding.headline}</h4>
      <ul>
        {finding.evidence.map((e, i) => (
          <li key={i}>{e}</li>
        ))}
      </ul>
      <div className="rec">
        <b>Recommendation</b>
        {finding.recommendation}
      </div>
    </div>
  );
}
