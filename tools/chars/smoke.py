import numpy as np, fetch, measure
from grid import PIXEL_M2
for yr in (1988, 2026):
    c, cands = fetch.pick(yr)
    print(f"=== {yr}: picked {c['id']}  {c['date']}  {c['platform']}  cc={c['cloud']}")
    s = fetch.read_scene(c["item"])
    v = s["valid"]
    print(f"    valid {v.mean()*100:.1f}%  cloudy {s['cloudy'].mean()*100:.1f}%")
    m = measure.mndwi(s["green"], s["swir"])
    fin = np.isfinite(m) & v
    print(f"    MNDWI over valid: min={np.nanmin(m[fin]):.3f} p5={np.percentile(m[fin],5):.3f} "
          f"med={np.median(m[fin]):.3f} p95={np.percentile(m[fin],95):.3f} max={np.nanmax(m[fin]):.3f}")
    print(f"    green med={np.median(s['green'][v]):.4f}  swir med={np.median(s['swir'][v]):.4f}")
    riv, water = measure.river_mask(s["green"], s["swir"], v)
    print(f"    water {water.sum()*PIXEL_M2/1e6:.1f} km2 ({water.mean()*100:.1f}%)  "
          f"river(largest) {riv.sum()*PIXEL_M2/1e6:.1f} km2  components kept {riv.sum()/max(water.sum(),1)*100:.1f}% of water")
    lab, recs = measure.chars(riv)
    print(f"    chars >=10ha: n={len(recs)}  total={sum(r['ha'] for r in recs):.0f} ha  "
          f"largest={max((r['ha'] for r in recs), default=0):.0f} ha")
    print(f"    spectrum {measure.size_spectrum(riv)}")
    print(f"    edge-lost {measure.edge_touching(riv)}")
