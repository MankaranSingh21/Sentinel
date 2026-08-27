import { Link } from "react-router-dom";

export interface PagerLink {
  to: string;
  title: string;
}

export default function Pager({ prev, next }: { prev?: PagerLink; next?: PagerLink }) {
  return (
    <div className="pager">
      {prev ? (
        <Link to={prev.to}>
          <div className="d">← Previous</div>
          <div className="t">{prev.title}</div>
        </Link>
      ) : (
        <span />
      )}
      {next ? (
        <Link className="next" to={next.to}>
          <div className="d">Next →</div>
          <div className="t">{next.title}</div>
        </Link>
      ) : (
        <span />
      )}
    </div>
  );
}
