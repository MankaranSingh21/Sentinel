# Sentinel — web

The React front end for the Sentinel field assessment. See the
[project README](../README.md) for what the system does and how the pipeline runs.

```bash
npm install
npm run dev      # http://localhost:5173
npm run build    # -> dist/
```

Content comes from `src/data/report.json`, which is generated from the pipeline's run
logs — no figure on the site is typed in by hand. Regenerate it after a pipeline run and
the site updates itself.

Deployed on Vercel with **Root Directory set to `web`**. `vercel.json` handles SPA
routing so deep links resolve, and caches `/media` aggressively.
