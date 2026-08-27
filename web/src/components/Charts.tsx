import type { SeriesPoint } from "../types";

/* Charts are plain SVG rendered declaratively. No charting library: the four
   shapes needed here are simple, and a dependency would cost more than it
   saves — in bundle size and in control over how they look. */

const MONO = "'IBM Plex Mono', monospace";

export interface BarRow {
  label: string;
  value: number;
  display?: string;
  sub?: string;
  color: string;
  faded?: boolean;
}

export function BarChart({
  rows,
  padL = 190,
  height = 240,
}: {
  rows: BarRow[];
  padL?: number;
  height?: number;
}) {
  const W = 900;
  const padR = 78,
    padT = 8,
    padB = 20;
  const max = Math.max(1, ...rows.map((r) => r.value));
  const bh = (height - padT - padB) / rows.length;

  return (
    <svg viewBox={`0 0 ${W} ${height}`} role="img" aria-label="Bar chart">
      {rows.map((r, i) => {
        const y = padT + i * bh;
        const h = Math.min(bh * 0.56, 30);
        const w = Math.max((r.value / max) * (W - padL - padR), 1.5);
        return (
          <g key={r.label}>
            <text
              x={padL - 12}
              y={y + h / 2 + 4}
              textAnchor="end"
              fill="#9AA6B6"
              fontSize="13"
              fontFamily="Barlow, sans-serif"
            >
              {r.label}
            </text>
            <rect
              x={padL}
              y={y}
              width={w}
              height={h}
              fill={r.color}
              rx={1}
              opacity={r.faded ? 0.38 : 1}
            />
            <text
              x={padL + w + 9}
              y={y + h / 2 + 4}
              fill="#E7ECF3"
              fontSize="12.5"
              fontFamily={MONO}
            >
              {r.display ?? r.value}
            </text>
            {r.sub && (
              <text
                x={padL - 12}
                y={y + h / 2 + 18}
                textAnchor="end"
                fill="#616D7D"
                fontSize="10.5"
                fontFamily={MONO}
              >
                {r.sub}
              </text>
            )}
          </g>
        );
      })}
    </svg>
  );
}

/** Stacked area of per-frame detection counts across a clip. */
export function AreaChart({
  series,
  height = 200,
}: {
  series: SeriesPoint[];
  height?: number;
}) {
  const W = 900;
  const padL = 34,
    padR = 8,
    padT = 8,
    padB = 22;
  const iw = W - padL - padR,
    ih = height - padT - padB;
  if (series.length < 2) return null;

  const peak = Math.max(1, ...series.map((d) => d.v + d.p + d.c));
  const keys: { k: keyof SeriesPoint; c: string }[] = [
    { k: "v", c: "#4CC9F0" },
    { k: "p", c: "#B5E853" },
    { k: "c", c: "#C77DFF" },
  ];

  const base = series.map(() => padT + ih);
  const bands = keys.map(({ k, c }) => {
    const top = series.map((s, i) => {
      const x = padL + (i / (series.length - 1)) * iw;
      const y = base[i] - ((s[k] as number) / peak) * ih;
      return { x, y };
    });
    const area =
      top.map((p, i) => `${i ? "L" : "M"}${p.x.toFixed(1)} ${p.y.toFixed(1)}`).join("") +
      series
        .map((_, i) => i)
        .reverse()
        .map((i) => `L${(padL + (i / (series.length - 1)) * iw).toFixed(1)} ${base[i].toFixed(1)}`)
        .join("") +
      "Z";
    const line = top
      .map((p, i) => `${i ? "L" : "M"}${p.x.toFixed(1)} ${p.y.toFixed(1)}`)
      .join("");
    top.forEach((p, i) => (base[i] = p.y));
    return { area, line, c };
  });

  return (
    <svg viewBox={`0 0 ${W} ${height}`} role="img" aria-label="Detections over time">
      {[0, 1, 2, 3].map((i) => {
        const y = padT + ih - (i / 3) * ih;
        return (
          <g key={i}>
            <line x1={padL} x2={W - padR} y1={y} y2={y} stroke="#1F2731" />
            <text x={padL - 7} y={y + 3.5} textAnchor="end" fill="#616D7D" fontSize="10" fontFamily={MONO}>
              {Math.round((peak * i) / 3)}
            </text>
          </g>
        );
      })}
      {bands.map((b, i) => (
        <g key={i}>
          <path d={b.area} fill={b.c} fillOpacity={0.2} />
          <path d={b.line} fill="none" stroke={b.c} strokeWidth={1.7} />
        </g>
      ))}
      <text x={padL} y={height - 6} fill="#616D7D" fontSize="10" fontFamily={MONO}>
        0s
      </text>
      <text x={W - padR} y={height - 6} textAnchor="end" fill="#616D7D" fontSize="10" fontFamily={MONO}>
        {series[series.length - 1].t}s
      </text>
    </svg>
  );
}

/** Time-to-collision distribution. Red is the severe band under 0.5 s. */
export function Histogram({
  values,
  cap = 1.5,
  height = 200,
}: {
  values: number[];
  cap?: number;
  height?: number;
}) {
  const W = 900;
  const padL = 34,
    padR = 10,
    padT = 8,
    padB = 26;
  const iw = W - padL - padR,
    ih = height - padT - padB;
  const NB = 15;
  const max = Math.max(cap, ...values, 0.1);
  const bins = new Array(NB).fill(0) as number[];
  values.forEach((v) => bins[Math.min(NB - 1, Math.floor((v / max) * NB))]++);
  const peak = Math.max(1, ...bins);

  return (
    <svg viewBox={`0 0 ${W} ${height}`} role="img" aria-label="Time-to-collision distribution">
      {bins.map((n, i) => {
        const bw = iw / NB;
        const x = padL + i * bw;
        const h = (n / peak) * ih;
        const mid = ((i + 0.5) / NB) * max;
        const fill = mid < 0.5 ? "#FF4D6A" : mid < 1.0 ? "#FFA62B" : "#4CC9F0";
        return (
          <g key={i}>
            <rect
              x={x + 1.5}
              y={padT + ih - h}
              width={bw - 3}
              height={Math.max(h, n ? 1.5 : 0)}
              fill={fill}
              rx={1}
            />
            {n > 0 && (
              <text
                x={x + bw / 2}
                y={padT + ih - h - 5}
                textAnchor="middle"
                fill="#616D7D"
                fontSize="9.5"
                fontFamily={MONO}
              >
                {n}
              </text>
            )}
          </g>
        );
      })}
      <line x1={padL} x2={W - padR} y1={padT + ih} y2={padT + ih} stroke="#31404F" />
      {[0, max / 2, max].map((v, i) => (
        <text
          key={i}
          x={padL + (v / max) * iw}
          y={height - 8}
          textAnchor={i === 0 ? "start" : i === 2 ? "end" : "middle"}
          fill="#616D7D"
          fontSize="10"
          fontFamily={MONO}
        >
          {v.toFixed(1)}s
        </text>
      ))}
    </svg>
  );
}

/** One tick per logged conflict, positioned by when it fired in the clip. */
export function EventStrip({ times, duration }: { times: number[]; duration: number }) {
  const W = 900,
    H = 60,
    padL = 8,
    padR = 8;
  const iw = W - padL - padR;
  return (
    <svg viewBox={`0 0 ${W} ${H}`} role="img" aria-label="Conflicts over time">
      <line x1={padL} x2={W - padR} y1={H / 2} y2={H / 2} stroke="#1F2731" strokeWidth={2} />
      {times.map((t, i) => {
        const x = padL + (t / duration) * iw;
        return (
          <line
            key={i}
            x1={x}
            x2={x}
            y1={H / 2 - 13}
            y2={H / 2 + 13}
            stroke="#FF4D6A"
            strokeWidth={1.6}
            opacity={0.8}
          />
        );
      })}
      {[0, duration / 2, duration].map((v, i) => (
        <text
          key={i}
          x={padL + (v / duration) * iw}
          y={H - 3}
          textAnchor={i === 0 ? "start" : i === 2 ? "end" : "middle"}
          fill="#616D7D"
          fontSize="10"
          fontFamily={MONO}
        >
          {v.toFixed(0)}s
        </text>
      ))}
    </svg>
  );
}
