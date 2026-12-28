import { useState, type FormEvent } from "react";
import { Link, useNavigate } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "../api/client";
import type { FuelType, Vehicle, VehicleClass } from "../api/types";
import { Empty, ErrorBox, Loading, Term } from "../components/ui";
import { CATALOGUE, FUEL_LABEL, MAKES, NOT_LISTED, classFor, modelYears } from "../data/cars";
import { peekFile } from "../lib/csvPeek";
import { num } from "../format";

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
        <div className="row wrap">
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

type Stream = "car" | "log";
const MAX_MB = 25;                                                                  // mirrors the upload page and the server; the server still decides
const YEARS = modelYears();

function AddVehicle({ onDone }: { onDone: () => void }) {
  const qc = useQueryClient();
  const nav = useNavigate();
  const [stream, setStream] = useState<Stream>("car");
  const [make, setMake] = useState(""), [model, setModel] = useState(""), [fuel, setFuel] = useState<FuelType>("petrol");
  const [cls, setCls] = useState<VehicleClass>("Class I - ICEV"), [clsTouched, setClsTouched] = useState(false);
  const [year, setYear] = useState(""), [name, setName] = useState(""), [nameTouched, setNameTouched] = useState(false);
  const [file, setFile] = useState<File | null>(null), [fileInfo, setFileInfo] = useState<string | null>(null), [fileError, setFileError] = useState<string | null>(null);

  const listed = make !== "" && make !== NOT_LISTED;
  const models = listed ? CATALOGUE[make] : [];
  const picked = models.find((m) => m.name === model) ?? null;
  const fuels: FuelType[] = picked ? [...picked.fuels, ...(picked.fuels.includes("other") ? [] : ["other" as FuelType])] : ["petrol", "diesel", "hybrid", "other"];

  // Everything the person has not changed by hand follows what they chose above it: the class follows the car and fuel, the name follows make and model.
  function update(next: { make?: string; model?: string; fuel?: FuelType }) {
    const mk = next.make ?? make, md = next.model ?? model;
    const m = mk && mk !== NOT_LISTED ? CATALOGUE[mk]?.find((x) => x.name === md) ?? null : null;
    let fl = next.fuel ?? fuel;
    if (m && !m.fuels.includes(fl) && fl !== "other") fl = m.fuels[0];
    setMake(mk); setModel(md); setFuel(fl);
    if (!clsTouched) setCls(m ? classFor(m.body, fl) : fl === "hybrid" ? "Class I - HEV" : cls === "Class I - HEV" ? "Class I - ICEV" : cls);
    if (!nameTouched) setName(m ? `${mk} ${m.name}` : "");
  }

  const m = useMutation({
    mutationFn: () => api.addVehicle({ name: name.trim(), vehicle_class: cls, fuel_type: fuel, model_year: Number(year) }),
    onSuccess: (v) => {
      void qc.invalidateQueries({ queryKey: ["vehicles"] });
      if (stream === "log" && file) nav(`/vehicles/${v.id}/upload`, { state: { file } });      // the upload page starts on this file at once
      else onDone();
    },
  });
  const submit = (e: FormEvent) => { e.preventDefault(); m.mutate(); };

  async function chooseLog(f: File | undefined | null) {
    setFile(null); setFileInfo(null); setFileError(null);
    if (!f) return;
    if (!/\.(csv|txt)$/i.test(f.name)) return setFileError("Please choose a CSV file (it ends in .csv).");
    if (f.size === 0) return setFileError("That file is empty.");
    if (f.size > MAX_MB * 1024 * 1024) return setFileError(`That file is ${num(f.size / 1048576, 1)} MB. The limit is ${MAX_MB} MB; trim the log to the trip you want.`);
    try {
      const p = await peekFile(f);
      setFile(f); setFileInfo(`${f.name} · ${num(f.size / 1024, 0)} KB · ${p.columns.length} columns`);
    } catch { setFileError("We could not read that file as a table. Check that it is a CSV with a header row."); }
  }

  const detailsReady = !!name.trim() && !!year && (listed ? !!picked : make === NOT_LISTED);
  const canSave = detailsReady && (stream === "car" || !!file) && !m.isPending;
  return (
    <form className="panel" onSubmit={submit} aria-labelledby="add-title" style={{ maxWidth: 620 }}>
      <h2 id="add-title">Add a vehicle</h2>
      <fieldset className="choice" style={{ border: 0, padding: 0, margin: "0 0 12px" }}>
        <legend className="small dim">How do you want to add it?</legend>
        <div className="row wrap" role="radiogroup" aria-label="How do you want to add it?">
          <div className={`tile pick${stream === "car" ? " on" : ""}`} style={{ cursor: "pointer" }} onClick={() => setStream("car")}>
            <label><input type="radio" name="stream" checked={stream === "car"} onChange={() => setStream("car")} aria-describedby="pick-car-d" /><strong> Pick my car</strong></label>
            <span id="pick-car-d" className="small dim" style={{ display: "block" }}>Choose the make, model and year from lists.</span>
          </div>
          <div className={`tile pick${stream === "log" ? " on" : ""}`} style={{ cursor: "pointer" }} onClick={() => setStream("log")}>
            <label><input type="radio" name="stream" checked={stream === "log"} onChange={() => setStream("log")} aria-describedby="pick-log-d" /><strong> Start from a driving log</strong></label>
            <span id="pick-log-d" className="small dim" style={{ display: "block" }}>Choose a trip file first, then say which car it came from.</span>
          </div>
        </div>
      </fieldset>

      {stream === "log" && (
        <div style={{ marginBottom: 8 }}>
          <label htmlFor="v-log">Driving log (CSV)</label>
          <input id="v-log" type="file" accept=".csv,.txt,text/csv" onChange={(e) => void chooseLog(e.target.files?.[0])} />
          {fileInfo && <p className="small" role="status">✓ {fileInfo}. It is checked when you save; nothing is sent until then.</p>}
          {fileError && <p className="small" role="alert" style={{ color: "var(--bad, #b42318)" }}>{fileError}</p>}
          <p className="hint">A log does not say which car it came from, so we ask for it below. The type you choose decides which trained model reads the log.</p>
        </div>
      )}

      <label htmlFor="v-make">Make</label>
      <select id="v-make" value={make} onChange={(e) => update({ make: e.target.value, model: "" })} required>
        <option value="" disabled>Choose a make…</option>
        {MAKES.map((k) => <option key={k} value={k}>{k}</option>)}
        <option value={NOT_LISTED}>My car is not listed</option>
      </select>
      {listed && (<>
        <label htmlFor="v-model">Model</label>
        <select id="v-model" value={model} onChange={(e) => update({ model: e.target.value })} required>
          <option value="" disabled>Choose a model…</option>
          {models.map((x) => <option key={x.name} value={x.name}>{x.name}</option>)}
        </select>
      </>)}

      {(picked || make === NOT_LISTED) && (<>
        <label htmlFor="v-fuel">Fuel</label>
        <select id="v-fuel" value={fuel} onChange={(e) => update({ fuel: e.target.value as FuelType })}>
          {fuels.map((f) => <option key={f} value={f}>{FUEL_LABEL[f]}</option>)}
        </select>
        {fuel !== "petrol" && <p className="hint" role="note">The models were trained on petrol vehicles only, so results for this vehicle will be less reliable. We say so on the report.</p>}

        <label htmlFor="v-class">Type of vehicle (<Term term="vehicle class">what is this?</Term>)</label>
        <select id="v-class" value={cls} onChange={(e) => { setCls(e.target.value as VehicleClass); setClsTouched(true); }}>
          {(Object.keys(CLASS_LABELS) as VehicleClass[]).map((k) => <option key={k} value={k}>{CLASS_LABELS[k]}</option>)}
        </select>
        <p className="hint">{picked ? "Filled in from your car and fuel; change it if it is wrong. " : ""}The type decides which trained model is used and which cars yours is compared with.</p>

        <label htmlFor="v-year">Model year</label>
        <select id="v-year" value={year} onChange={(e) => setYear(e.target.value)} required>
          <option value="" disabled>Choose the year…</option>
          {YEARS.map((y) => <option key={y} value={y}>{y}</option>)}
        </select>

        <label htmlFor="v-name">Name</label>
        <input id="v-name" value={name} onChange={(e) => { setName(e.target.value); setNameTouched(true); }} required maxLength={80} placeholder="e.g. Family hatchback" />
        <p className="hint">This is how the car appears in your list. Change it if you like.</p>
      </>)}

      {m.isError && <ErrorBox error={m.error} />}
      <p style={{ display: "flex", gap: 8, marginTop: 20 }}>
        <button className="btn" type="submit" disabled={!canSave}>{m.isPending ? "Saving…" : stream === "log" ? "Save vehicle and upload the log" : "Save vehicle"}</button>
        <button className="btn ghost" type="button" onClick={onDone}>Cancel</button>
      </p>
    </form>
  );
}
