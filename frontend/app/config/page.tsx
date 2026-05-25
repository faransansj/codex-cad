"use client";

import Link from "next/link";
import { useEffect, useState } from "react";

const API_BASE = process.env.NEXT_PUBLIC_API_BASE ?? "http://localhost:8000";

const defaultConfig = {
  printer_profile: {
    printer_name: "Bambu Lab P1P",
    technology: "FDM",
    build_volume_mm: [256, 256, 256],
    nozzle_diameter_mm: 0.4,
    layer_height_mm: 0.2,
    material: "PLA",
  },
  manufacturing_rules: {
    min_wall_thickness_mm: 1.2,
    recommended_wall_thickness_mm: 2.0,
    hole_clearance_mm: 0.2,
    fit_clearance_mm: 0.3,
    overhang_limit_deg: 45,
  },
  hardware_defaults: {
    default_screw: "M3",
    m3_clearance_hole_mm: 3.2,
    m3_insert_hole_mm: 4.2,
    m3_boss_outer_diameter_mm: 7.0,
    use_heat_set_inserts: false,
  },
};

export default function ConfigPage() {
  const [config, setConfig] = useState<any>(defaultConfig);
  const [saved, setSaved] = useState(false);

  useEffect(() => {
    fetch(`${API_BASE}/api/config`)
      .then((response) => response.json())
      .then(setConfig)
      .catch(() => undefined);
  }, []);

  function update(path: string, value: any) {
    setSaved(false);
    setConfig((current: any) => {
      const next = structuredClone(current);
      const keys = path.split(".");
      let target = next;
      for (const key of keys.slice(0, -1)) target = target[key];
      target[keys[keys.length - 1]] = value;
      return next;
    });
  }

  async function save() {
    const response = await fetch(`${API_BASE}/api/config`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(config),
    });
    if (response.ok) setSaved(true);
  }

  return (
    <main className="stack">
      <div className="topbar">
        <h1>Manufacturing Config</h1>
        <nav className="nav">
          <Link href="/">Dashboard</Link>
          <Link href="/new">New Model</Link>
          <Link href="/doctor">Doctor</Link>
        </nav>
      </div>

      <section className="panel stack">
        <div className="grid">
          <label>Printer name<input value={config.printer_profile.printer_name} onChange={(event) => update("printer_profile.printer_name", event.target.value)} /></label>
          <label>Technology<select value={config.printer_profile.technology} onChange={(event) => update("printer_profile.technology", event.target.value)}><option>FDM</option><option>SLA</option><option>SLS</option></select></label>
          <label>Build volume X<input type="number" value={config.printer_profile.build_volume_mm[0]} onChange={(event) => update("printer_profile.build_volume_mm.0", Number(event.target.value))} /></label>
          <label>Build volume Y<input type="number" value={config.printer_profile.build_volume_mm[1]} onChange={(event) => update("printer_profile.build_volume_mm.1", Number(event.target.value))} /></label>
          <label>Build volume Z<input type="number" value={config.printer_profile.build_volume_mm[2]} onChange={(event) => update("printer_profile.build_volume_mm.2", Number(event.target.value))} /></label>
          <label>Nozzle diameter<input type="number" step="0.05" value={config.printer_profile.nozzle_diameter_mm} onChange={(event) => update("printer_profile.nozzle_diameter_mm", Number(event.target.value))} /></label>
          <label>Layer height<input type="number" step="0.05" value={config.printer_profile.layer_height_mm} onChange={(event) => update("printer_profile.layer_height_mm", Number(event.target.value))} /></label>
          <label>Material<input value={config.printer_profile.material} onChange={(event) => update("printer_profile.material", event.target.value)} /></label>
          <label>Default screw<select value={config.hardware_defaults.default_screw} onChange={(event) => update("hardware_defaults.default_screw", event.target.value)}><option>M2</option><option>M2.5</option><option>M3</option><option>M4</option></select></label>
          <label>Fit clearance<input type="number" step="0.05" value={config.manufacturing_rules.fit_clearance_mm} onChange={(event) => update("manufacturing_rules.fit_clearance_mm", Number(event.target.value))} /></label>
          <label>Hole clearance<input type="number" step="0.05" value={config.manufacturing_rules.hole_clearance_mm} onChange={(event) => update("manufacturing_rules.hole_clearance_mm", Number(event.target.value))} /></label>
          <label>Min wall thickness<input type="number" step="0.1" value={config.manufacturing_rules.min_wall_thickness_mm} onChange={(event) => update("manufacturing_rules.min_wall_thickness_mm", Number(event.target.value))} /></label>
          <label>Heat-set inserts<select value={String(config.hardware_defaults.use_heat_set_inserts)} onChange={(event) => update("hardware_defaults.use_heat_set_inserts", event.target.value === "true")}><option value="false">No</option><option value="true">Yes</option></select></label>
        </div>
        <button onClick={save}>Save Config</button>
        {saved && <span>Saved.</span>}
      </section>
    </main>
  );
}
