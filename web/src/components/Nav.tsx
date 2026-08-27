import { NavLink, Link } from "react-router-dom";

const LINKS = [
  { to: "/", label: "Overview", end: true },
  { to: "/clips", label: "Clips" },
  { to: "/analysis", label: "Analysis" },
  { to: "/method", label: "Method" },
];

export default function Nav() {
  return (
    <nav className="nav">
      <div className="wrap nav-in">
        <Link className="mark" to="/">
          <svg viewBox="0 0 32 32" aria-hidden="true">
            <path
              d="M16 2 3 8v9c0 7.4 5.3 12.4 13 15 7.7-2.6 13-7.6 13-15V8L16 2Z"
              fill="none" stroke="#FFA62B" strokeWidth="1.6" strokeLinejoin="round"
            />
            <circle cx="16" cy="15" r="4.4" fill="none" stroke="#4CC9F0" strokeWidth="1.4" />
            <circle cx="16" cy="15" r="1.5" fill="#FFA62B" />
          </svg>
          <b>
            Sen<em>ti</em>nel
          </b>
        </Link>
        <div className="nav-links">
          {LINKS.map((l) => (
            <NavLink key={l.to} to={l.to} end={l.end}
              className={({ isActive }) => (isActive ? "on" : undefined)}>
              {l.label}
            </NavLink>
          ))}
          {/* The live console is a standalone canvas app, served as a static
              page rather than ported into React — it shares nothing with the
              report beyond the palette. */}
          <a className="out" href="/console.html" target="_blank" rel="noopener">
            Console
          </a>
        </div>
      </div>
    </nav>
  );
}
