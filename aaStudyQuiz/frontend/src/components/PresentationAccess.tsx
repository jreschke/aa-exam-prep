import { useEffect, useState } from "react";
import { api } from "@/lib/apiClient";
import styles from "./SourceReference.module.css";

export function PresentationAccess() {
  const [isAdmin, setAdmin] = useState(false);
  const [ids, setIds] = useState<string[]>([]);
  const [id, setId] = useState("");
  const [busy, setBusy] = useState(true);
  const [message, setMessage] = useState("");
  useEffect(() => {
    api.presentationUsers().then(users => { setAdmin(true); setIds(users); }).catch(() => setMessage("Could not load approvals."))
      .finally(() => setBusy(false));
  }, []);
  async function change(user: string, approved: boolean) {
    setBusy(true);
    try {
      await api.setPresentationAccess(user, approved);
      setIds(prev => [ ...(approved ? [user] : []), ...prev.filter(v => v !== user) ]);
      setMessage(approved ? "Presentation access granted." : "Presentation access revoked.");
      setId("");
    } catch { setMessage("Could not update access. Check the user ID and try again."); }
    finally { setBusy(false); }
  }
  if (!isAdmin) return message ? <p role="alert">{message}</p> : null;
  return <section className={styles.access}>
    <h2>Presentation access</h2>
    <p>Approved accounts can open full presentations. Quiz access stays the same.</p>
    <form onSubmit={e => { e.preventDefault(); void change(id.trim().toLowerCase(), true); }}>
      <input aria-label="Supabase user ID" placeholder="Supabase user ID" required value={id}
        pattern="[a-fA-F0-9]{8}-[a-fA-F0-9]{4}-[a-fA-F0-9]{4}-[a-fA-F0-9]{4}-[a-fA-F0-9]{12}"
        onChange={e => setId(e.target.value)} />
      <button disabled={busy}>Approve</button>
    </form>
    <div role="status">{message}</div>
    <ul style={{padding:0}}>{ids.map(user => <li key={user}><code>{user}</code>
      <button disabled={busy} onClick={() => void change(user,false)}>Revoke</button></li>)}</ul>
  </section>;
}
