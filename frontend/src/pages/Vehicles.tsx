import { useState, type FormEvent } from "react";
import { Link } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "../api/client";
import type { FuelType, Vehicle, VehicleClass } from "../api/types";
import { Empty, ErrorBox, Loading, Term } from "../components/ui";

export const CLASS_LABELS: Record<VehicleClass, string> = {
  "Class I - ICEV": "Class I: ordinary car (petrol or diesel engine only)",
  "Class I - HEV": "Class I: hybrid car (engine plus battery)",
  "Class II": "Class II: larger vehicle (van, SUV, light truck)",
};
const POSTERS: Record<VehicleClass, string> = { "Class I - ICEV": "", "Class I - HEV": "hev", "Class II": "big" };

export function Vehicles() {
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ["vehicles"], queryFn: api.vehicles });
  const [adding, setAdding] = useState(false);
  const del = useMutation({ mutationFn: api.deleteVehicle, onSuccess: () => qc.invalidateQueries({ queryKey: ["vehicles"] }) });
  return (
    <main id="main">
      <h1 style={{ fontSize: "2.2rem" }}>My vehicles</h1>
      {q.isPending && <Loading what="your vehicles" />}
      {q.isError && <ErrorBox error={q.error} retry={() => void q.refetch()} />}
      {q.data && q.data.length === 0 && !adding && (
        <Empty title="No vehicles yet"><p>Add the car you want a report for. It takes ten seconds, and you can change it later.</p></Empty>
      )}
      {q.data && (
        <div className="row wrap" aria-label="Vehicles">
          {q.data.map((v) => <VehicleTile key={v.id} v={v} onDelete={() => del.mutate(v.id)} deleting={del.isPending} />)}
          {!adding && <button className="tile add" onClick={() => setAdding(true)}><span className="plus" aria-hidden="true">+</span>Add a vehicle</button>}
        </div>
      )}
      {del.isError && <ErrorBox error={del.error} />}
      {adding && <AddVehicle onDone={() => setAdding(false)} />}
    </main>
  );
}

function VehicleTile({ v, onDelete, deleting }: { v: Vehicle; onDelete: () => void; deleting: boolean }) {
  const [confirm, setConfirm] = useState(false);
  return (
    <div className="tile hoverable">
      <div className={`poster ${POSTERS[v.vehicle_class]}`} aria-hidden="true" />
      <span className="kicker">{v.vehicle_class.replace(" - ", " · ")} · {v.fuel_type}{v.model_year ? ` · ${v.model_year}` : ""}</span>
      <h3 style={{ margin: "2px 0 8px" }}><Link to={`/vehicles/${v.id}`}>{v.name}</Link></h3>
      {v.warnings.map((w) => <p key={w} className="small dim" style={{ margin: "0 0 6px" }}>⚠ {w}</p>)}
      <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
        <Link className="btn" to={`/vehicles/${v.id}/upload`}>Upload a log</Link>
        {!confirm
          ? <button className="btn ghost" onClick={() => setConfirm(true)} aria-label={`Delete ${v.name}`}>Delete</button>
          : <>
              <button className="btn danger" onClick={onDelete} disabled={deleting}>Yes, delete it and its reports</button>
              <button className="btn ghost" onClick={() => setConfirm(false)}>Keep</button>
            </>}
      </div>
    </div>
  );
}

function AddVehicle({ onDone }: { onDone: () => void }) {
  const qc = useQueryClient();
  const [name, setName] = useState(""), [cls, setCls] = useState<VehicleClass>("Class I - ICEV"), [fuel, setFuel] = useState<FuelType>("petrol"), [year, setYear] = useState("");
  const m = useMutation({
    mutationFn: () => api.addVehicle({ name: name.trim(), vehicle_class: cls, fuel_type: fuel, model_year: year ? Number(year) : null }),
    onSuccess: () => { void qc.invalidateQueries({ queryKey: ["vehicles"] }); onDone(); },
  });
  const submit = (e: FormEvent) => { e.preventDefault(); m.mutate(); };
  return (
    <form className="panel" onSubmit={submit} aria-labelledby="add-title" style={{ maxWidth: 560 }}>
      <h2 id="add-title">Add a vehicle</h2>
      <label htmlFor="v-name">Name</label>
      <input id="v-name" value={name} onChange={(e) => setName(e.target.value)} required maxLength={80} placeholder="e.g. Family hatchback" />
      <label htmlFor="v-class">Type of vehicle (<Term term="vehicle class">what is this?</Term>)</label>
      <select id="v-class" value={cls} onChange={(e) => setCls(e.target.value as VehicleClass)}>
        {(Object.keys(CLASS_LABELS) as VehicleClass[]).map((k) => <option key={k} value={k}>{CLASS_LABELS[k]}</option>)}
      </select>
      <p className="hint">The type decides which trained model is used and which cars yours is compared with.</p>
      <label htmlFor="v-fuel">Fuel</label>
      <select id="v-fuel" value={fuel} onChange={(e) => setFuel(e.target.value as FuelType)}>
        <option value="petrol">Petrol</option><option value="diesel">Diesel</option><option value="hybrid">Hybrid</option><option value="other">Other</option>
      </select>
      {fuel !== "petrol" && <p className="hint" role="note">The models were trained on petrol vehicles only, so results for this vehicle will be less reliable. We say so on the report.</p>}
      <label htmlFor="v-year">Model year (optional)</label>
      <input id="v-year" inputMode="numeric" pattern="[0-9]{4}" value={year} onChange={(e) => setYear(e.target.value)} maxLength={4} />
      {m.isError && <ErrorBox error={m.error} />}
      <p style={{ display: "flex", gap: 8, marginTop: 20 }}>
        <button className="btn" type="submit" disabled={m.isPending || !name.trim()}>{m.isPending ? "Saving…" : "Save vehicle"}</button>
        <button className="btn ghost" type="button" onClick={onDone}>Cancel</button>
      </p>
    </form>
  );
}
