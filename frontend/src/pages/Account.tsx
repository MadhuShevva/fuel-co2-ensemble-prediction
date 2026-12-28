import { useState, type FormEvent } from "react";
import { useNavigate } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "../api/client";
import { useAuth } from "../auth/AuthProvider";
import { ErrorBox, Loading } from "../components/ui";

export function Account() {
  const { user, signOut } = useAuth();
  const qc = useQueryClient(), nav = useNavigate();
  const me = useQuery({ queryKey: ["me"], queryFn: api.me });
  const [name, setName] = useState<string | null>(null);
  const save = useMutation({ mutationFn: (n: string) => api.updateMe(n), onSuccess: (m) => { qc.setQueryData(["me"], m); setName(null); } });
  const [confirmText, setConfirmText] = useState("");
  const del = useMutation({ mutationFn: api.deleteAccount, onSuccess: async () => { qc.clear(); await signOut(); nav("/", { replace: true }); } });
  const shown = name ?? me.data?.display_name ?? "";
  const submit = (e: FormEvent) => { e.preventDefault(); if (name !== null && name.trim()) save.mutate(name.trim()); };
  return (
    <main id="main">
      <h1 style={{ fontSize: "2.2rem" }}>Account</h1>
      <section className="panel" aria-labelledby="profile-title" style={{ maxWidth: 560 }}>
        <h2 id="profile-title">Profile</h2>
        {me.isPending && <Loading what="your profile" />}
        {me.isError && <ErrorBox error={me.error} retry={() => void me.refetch()} />}
        {me.data && (
          <form onSubmit={submit}>
            <p className="dim">Signed in as <strong>{user?.label}</strong></p>
            <label htmlFor="dn">Display name</label>
            <input id="dn" value={shown} maxLength={60} onChange={(e) => setName(e.target.value)} />
            {save.isError && <ErrorBox error={save.error} />}
            <p style={{ marginTop: 16 }}><button className="btn" type="submit" disabled={name === null || !name.trim() || save.isPending}>{save.isPending ? "Saving…" : "Save"}</button></p>
          </form>
        )}
      </section>
      <section className="panel error" aria-labelledby="del-title" style={{ maxWidth: 560 }}>
        <h2 id="del-title">Delete my data and account</h2>
        <p>This permanently deletes your vehicles, uploaded files, reports and chats{" "}and then your sign-in account. We cannot bring them back.</p>
        <label htmlFor="confirm">Type <strong>delete</strong> to confirm</label>
        <input id="confirm" value={confirmText} onChange={(e) => setConfirmText(e.target.value)} autoComplete="off" />
        {del.isError && <ErrorBox error={del.error} />}
        <p style={{ marginTop: 16 }}><button className="btn danger" disabled={confirmText.trim().toLowerCase() !== "delete" || del.isPending} onClick={() => del.mutate()}>{del.isPending ? "Deleting…" : "Delete everything"}</button></p>
      </section>
    </main>
  );
}
