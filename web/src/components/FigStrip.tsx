export interface Fig {
  v: string | number;
  unit?: string;
  k: string;
}

export default function FigStrip({ figs }: { figs: Fig[] }) {
  return (
    <div className="strip">
      {figs.map((f) => (
        <div className="fig" key={f.k}>
          <div className="v num">
            {f.v}
            {f.unit && <small>{f.unit}</small>}
          </div>
          <div className="k">{f.k}</div>
        </div>
      ))}
    </div>
  );
}
