// The yearly sustainability report: water (given, pumped, rain kept), energy (solar, pumps, fuel), carbon (held in
// soil and trees, gained, given off) and how the farm is grown (organic inputs, plant and bird kinds). Printable.
import { useEffect, useState } from 'react'
import { getWork, type Settings } from './farm'
import { num, YearPick } from './Register'

type S = { year: number
  water: { irrigation_m3: number; groundwater_m3: number; runs: number; rain_m3: number; kept_m3: number; kept_pct: number | null; stored_l: number; roof_l: number; per_kg_l: number | null; irrigation_vs_rain_pct: number | null; by_source: { source: string; litres: number }[]; how: string }
  energy: { solar_kwp: number; battery_kwh: number; solar_kwh_year_est: number; pump_kwh: number; grid_kwh: number; fuel_l: { diesel: number; petrol: number }; how: string }
  carbon: { soil_t_co2: number; plants_t_co2: number; total_t_co2: number; yearly_t_co2: number; fuel_t_co2: number; grid_t_co2: number; solar_avoided_t_co2: number; net_yearly_t_co2: number; oc_pct: number; oc_from: string; plants: number; how: string[] }
  inputs: { bought: number; organic_ok: number; flags: number; organic_pct: number | null }
  nature: { plant_species: number; bird_species: number | null }
  harvest: { kg: number; by_crop: { crop: string; kg: number }[] }
  sources: string[] }

export function SustainReport({ settings, year, setYear }: { settings: Settings; year: number; setYear: (y: number) => void }) {
  const [s, setS] = useState<S | null>(null)
  const [err, setErr] = useState('')
  useEffect(() => { let on = true; setErr(''); setS((o) => (o?.year === year ? o : null)); getWork<S>(settings, 'sustainability', { year }).then((x) => { if (on) setS(x) }).catch((e: Error) => { if (on) setErr(e.message) }); return () => { on = false } }, [settings, year])
  return (
    <>
      <div className="row no-print rp-bar"><YearPick year={year} setYear={setYear} /><button className="primary" onClick={() => window.print()}>Print</button></div>
      {!s ? <p className="hint">{err || 'Working it out…'}</p> : (
        <article className="report sustain">
          <header className="r-head"><p className="eyebrow">Sustainability report</p><h1 className="serif">The farm's water, energy and carbon in {s.year}</h1>
            <p>Worked out from the farm's own records: the watering register, the machines and buildings, the bills, the plants and the weather.</p></header>
          <section className="r-tiles">
            <div className="r-tile water"><span>💧</span><b>{num(s.water.irrigation_m3)} m³</b><small>water given to the plants</small></div>
            <div className="r-tile rain"><span>🌧️</span><b>{s.water.kept_pct != null ? `${num(s.water.kept_pct, 0)}%` : '—'}</b><small>of the rain kept on the land</small></div>
            <div className="r-tile sun"><span>☀️</span><b>{num(s.energy.solar_kwp)} kWp</b><small>of solar, about {num(s.energy.solar_kwh_year_est, 0)} kWh a year</small></div>
            <div className="r-tile carbon"><span>🌳</span><b>{num(s.carbon.total_t_co2, 0)} t CO₂</b><small>held in the soil and the trees</small></div>
          </section>
          <section>
            <h2>Water</h2>
            <table><tbody>
              <tr><td>Water given by irrigation</td><td className="n">{num(s.water.irrigation_m3)} m³ in {s.water.runs} waterings</td></tr>
              <tr><td>Of it from the ground (borewell, open well)</td><td className="n">{num(s.water.groundwater_m3)} m³</td></tr>
              <tr><td>Rain on the land</td><td className="n">{num(s.water.rain_m3, 0)} m³</td></tr>
              <tr><td>Rain kept on the land (soaked in or stored)</td><td className="n">{num(s.water.kept_m3, 0)} m³{s.water.kept_pct != null ? ` (${num(s.water.kept_pct, 0)}%)` : ''}</td></tr>
              <tr><td>Irrigation as a share of the rain</td><td className="n">{s.water.irrigation_vs_rain_pct != null ? `${num(s.water.irrigation_vs_rain_pct)}%` : '—'}</td></tr>
              <tr><td>Water stored in ponds, wells and tanks</td><td className="n">{num(s.water.stored_l / 1000, 0)} m³</td></tr>
              <tr><td>Roof water that can be caught in a year</td><td className="n">{num(s.water.roof_l / 1000, 0)} m³</td></tr>
              <tr><td>Water for each kg harvested</td><td className="n">{s.water.per_kg_l != null ? `${num(s.water.per_kg_l, 0)} L` : '—'}</td></tr>
            </tbody></table>
            <p className="r-how">{s.water.how}</p>
          </section>
          <section>
            <h2>Energy</h2>
            <table><tbody>
              <tr><td>Solar panels</td><td className="n">{num(s.energy.solar_kwp)} kWp, about {num(s.energy.solar_kwh_year_est, 0)} kWh a year</td></tr>
              <tr><td>Battery store</td><td className="n">{num(s.energy.battery_kwh)} kWh</td></tr>
              <tr><td>Pumps' energy for irrigation</td><td className="n">{num(s.energy.pump_kwh)} kWh</td></tr>
              <tr><td>Grid electricity bought</td><td className="n">{num(s.energy.grid_kwh)} kWh</td></tr>
              <tr><td>Fuel bought</td><td className="n">{num(s.energy.fuel_l.diesel)} L diesel, {num(s.energy.fuel_l.petrol)} L petrol</td></tr>
            </tbody></table>
            <p className="r-how">{s.energy.how}</p>
          </section>
          <section>
            <h2>Carbon</h2>
            <table><tbody>
              <tr><td>Held in the top 30 cm of soil</td><td className="n">{num(s.carbon.soil_t_co2, 0)} t CO₂ (organic carbon {num(s.carbon.oc_pct, 2)}%, {s.carbon.oc_from})</td></tr>
              <tr><td>Held in the wood of {s.carbon.plants} plants put in</td><td className="n">{num(s.carbon.plants_t_co2)} t CO₂</td></tr>
              <tr><td>Taken in by the plants this year</td><td className="n">{num(s.carbon.yearly_t_co2)} t CO₂</td></tr>
              <tr><td>Given off by fuel and grid power</td><td className="n">{num(s.carbon.fuel_t_co2 + s.carbon.grid_t_co2, 2)} t CO₂</td></tr>
              <tr><td>Kept out of the air by the solar power</td><td className="n">{num(s.carbon.solar_avoided_t_co2)} t CO₂</td></tr>
              <tr><td><b>Net taken in this year</b></td><td className="n"><b>{num(s.carbon.net_yearly_t_co2)} t CO₂</b></td></tr>
            </tbody></table>
            {s.carbon.how.map((h, i) => <p key={i} className="r-how">{h}</p>)}
          </section>
          <section>
            <h2>How it is grown</h2>
            <table><tbody>
              <tr><td>Inputs bought</td><td className="n">{s.inputs.bought}{s.inputs.organic_pct != null ? `, ${s.inputs.organic_pct}% certified or allowed in organic` : ''}</td></tr>
              <tr><td>Inputs organic standards don't allow</td><td className="n">{s.inputs.flags}</td></tr>
              <tr><td>Kinds of plants growing</td><td className="n">{s.nature.plant_species}</td></tr>
              {s.nature.bird_species != null && <tr><td>Kinds of birds heard or seen this year</td><td className="n">{s.nature.bird_species}</td></tr>}
              <tr><td>Harvest</td><td className="n">{num(s.harvest.kg)} kg{s.harvest.by_crop.length ? ` (${s.harvest.by_crop.slice(0, 4).map((c) => `${c.crop} ${num(c.kg)} kg`).join(', ')})` : ''}</td></tr>
            </tbody></table>
          </section>
          <footer className="r-foot">{s.sources.map((x, i) => <p key={i}>{x}</p>)}</footer>
        </article>
      )}
    </>
  )
}
