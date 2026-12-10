// Sends Paul's "asking for an update" emails from the Action Items Board through his Gmail.
// Only the board admin can use it. Needs the GMAIL_APP_PASSWORD secret.
import { createClient } from "npm:@supabase/supabase-js@2.117.2";
import nodemailer from "npm:nodemailer@10.6.1";
import { buildEmail, type Task } from "./email.ts";

const ORIGIN = "https://chalmersp-bot.github.io";
const cors = {
  "Access-Control-Allow-Origin": ORIGIN,
  "Access-Control-Allow-Headers": "authorization, x-client-info, apikey, content-type, x-supabase-api-version",
  "Access-Control-Allow-Methods": "POST, OPTIONS",
};
const json = (body: unknown, status = 200) =>
  new Response(JSON.stringify(body), { status, headers: { ...cors, "Content-Type": "application/json" } });
const isEmail = (s: unknown): s is string => typeof s === "string" && s.length < 255 && /^[^\s@<>,;:"()[\]\\]+@[^\s@<>,;:"()[\]\\]+\.[a-z]{2,}$/i.test(s);
const clean = (s: unknown, max: number) => String(s ?? "").trim().slice(0, max);

function publishableKey(): string {
  try { const k = JSON.parse(Deno.env.get("SUPABASE_PUBLISHABLE_KEYS") ?? "")["default"]; if (k) return k; } catch { /* older projects */ }
  return Deno.env.get("SUPABASE_ANON_KEY") ?? "";
}

Deno.serve(async (req) => {
  if (req.method === "OPTIONS") return new Response("ok", { headers: cors });
  if (req.method !== "POST") return json({ error: "Not allowed" }, 405);

  // Who is asking? Runs as the caller, so the database's own access rules apply too.
  const auth = req.headers.get("Authorization") ?? "";
  const db = createClient(Deno.env.get("SUPABASE_URL")!, publishableKey(), {
    global: { headers: { Authorization: auth } }, auth: { persistSession: false, autoRefreshToken: false },
  });
  const { data: who } = await db.auth.getUser(auth.replace(/^Bearer\s+/i, ""));
  const sender = who?.user?.email?.toLowerCase();
  // The database returns the access list to the admin only; everyone else gets no rows
  const { data: access } = sender ? await db.rpc("board_access_status") : { data: null };
  if (!sender || !access?.length) return json({ error: "Only Paul can send these." }, 403);

  const pass = (Deno.env.get("GMAIL_APP_PASSWORD") ?? "").replace(/\s+/g, "");
  let body: any;
  try { body = await req.json(); } catch { return json({ error: "Bad request" }, 400); }
  if (body?.action === "status") return json({ ready: !!pass });
  if (body?.action !== "send") return json({ error: "Bad request" }, 400);
  if (!pass) return json({ error: "Sending isn't set up yet." }, 503);

  const subject = clean(body.subject, 200).replace(/[\r\n]+/g, " ");
  const message = clean(body.message, 4000);
  // Replies may only go to Paul: the account that sends, or his address on the access list
  const mine = [...access.filter((a: any) => a.name === "Paul").map((a: any) => a.email), sender];
  const replyTo = mine.includes(body.replyTo) ? body.replyTo : mine[0];
  const emails = Array.isArray(body.emails) ? body.emails : [];
  if (!subject || !message || !emails.length || emails.length > 20) return json({ error: "Bad request" }, 400);
  for (const e of emails) {
    if (!Array.isArray(e?.to) || !e.to.length || e.to.length > 20 || !e.to.every((r: any) => isEmail(r?.email) && clean(r?.name, 80))) return json({ error: "An email address doesn't look right." }, 400);
    if (!Array.isArray(e.taskIds) || !e.taskIds.length || e.taskIds.length > 100) return json({ error: "Bad request" }, 400);
  }

  // Task details come from the database, not from the page
  const ids = [...new Set(emails.flatMap((e: any) => e.taskIds.map(String)))];
  const { data: rows, error } = await db.from("tasks")
    .select("id,title,due_date,status,priority,assignee_name,collaborators").in("id", ids).neq("status", "Completed");
  if (error) return json({ error: "Couldn't read the tasks. Nothing was sent." }, 500);
  const onBoard = new Set(access.map((a: any) => a.email));
  const today = new Intl.DateTimeFormat("en-CA", { timeZone: "America/Denver" }).format(new Date());

  const smtp = nodemailer.createTransport({ host: "smtp.gmail.com", port: 465, secure: true, auth: { user: sender, pass } });
  const results = [];
  for (const e of emails) {
    const names = e.to.map((r: any) => clean(r.name, 80));
    const tasks = ((rows ?? []) as Task[]).filter((t) => e.taskIds.includes(t.id));
    if (!tasks.length) { results.push({ names, ok: false, error: "those tasks are already done or gone" }); continue; }
    const { text, html } = buildEmail({ names, message, tasks, today, boardLink: e.to.every((r: any) => onBoard.has(r.email.toLowerCase())) });
    try {
      await smtp.sendMail({
        from: { name: "Paul Chalmers", address: sender }, replyTo,
        to: e.to.map((r: any) => ({ name: clean(r.name, 80), address: r.email })), subject, text, html,
      });
      results.push({ names, ok: true });
    } catch (err: any) {
      console.error("send failed", err?.code, err?.responseCode);
      results.push({ names, ok: false, error: err?.code === "EAUTH" ? "Gmail didn't accept the app password" : "Gmail couldn't send it" });
    }
  }
  smtp.close();
  return json({ results });
});
