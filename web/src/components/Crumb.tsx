import { Link } from "react-router-dom";
import { Fragment } from "react";

export default function Crumb({ parts }: { parts: { t: string; to?: string }[] }) {
  return (
    <div className="crumb">
      {parts.map((p, i) => (
        <Fragment key={i}>
          {p.to ? <Link to={p.to}>{p.t}</Link> : <span>{p.t}</span>}
          {i < parts.length - 1 && <span>/</span>}
        </Fragment>
      ))}
    </div>
  );
}
