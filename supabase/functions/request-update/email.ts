// Builds the "how is this going?" email. Pure functions, no network, so it can be tested on its own.
export type Task = {
  id: string; title: string; due_date: string | null; status: string; priority: string;
  assignee_name: string; collaborators: string[];
};
export const BOARD_URL = "https://chalmersp-bot.github.io/action-items-board/";

const esc = (s: unknown) =>
  String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]!));

export function listNames(names: string[]): string {
  if (names.length <= 1) return names[0] ?? "";
  return names.slice(0, -1).join(", ") + " and " + names[names.length - 1];
}
export function fmtDate(d: string): string {
  return new Date(d + "T00:00:00Z").toLocaleDateString("en-US", { month: "short", day: "numeric", timeZone: "UTC" });
}
export function dueText(t: Task, today: string): string {
  if (!t.due_date) return "No due date";
  return (t.due_date < today ? "Overdue, was due " : "Due ") + fmtDate(t.due_date);
}
// One heading per owner on a group email; one person just gets a plain list
export function groupTasks(tasks: Task[], byOwner: boolean): { owner: string; tasks: Task[] }[] {
  const sorted = [...tasks].sort((a, b) => (a.due_date ?? "9999").localeCompare(b.due_date ?? "9999") || a.title.localeCompare(b.title));
  const groups: { owner: string; tasks: Task[] }[] = [];
  for (const t of sorted) {
    const owner = !byOwner ? "" : t.assignee_name === "Leaders" ? "All leaders" : t.assignee_name;
    const g = groups.find((x) => x.owner === owner);
    if (g) g.tasks.push(t); else groups.push({ owner, tasks: [t] });
  }
  return groups;
}

export function buildEmail(o: { names: string[]; message: string; tasks: Task[]; today: string; boardLink: boolean }) {
  const groups = groupTasks(o.tasks, o.names.length > 1);
  const headed = groups.length > 1;
  const hello = `Hi ${listNames(o.names)},`;
  const foot = o.boardLink
    ? "Just reply to this email, or update the task on the board."
    : "Just reply to this email.";
  // To one person, name whoever else is on the task; on a group email, the co-owners
  const others = (t: Task) => t.assignee_name === "Leaders" ? [] :
    (o.names.length === 1 ? [t.assignee_name, ...(t.collaborators ?? [])].filter((n) => n !== o.names[0] && n !== "Paul") : t.collaborators ?? []);
  const detail = (t: Task) => [dueText(t, o.today), t.status, t.priority ? t.priority + " priority" : "",
    others(t).length ? "With " + others(t).join(", ") : ""].filter(Boolean);

  const text = [hello, "", o.message, "",
    ...groups.flatMap((g) => [...(headed ? [g.owner] : []), ...g.tasks.map((t) => `- ${t.title} (${detail(t).join("; ")})`), ""]),
    "Thanks,", "Paul", "", foot, ...(o.boardLink ? [BOARD_URL] : [])].join("\n");

  const card = (t: Task) => {
    const late = !!t.due_date && t.due_date < o.today;
    const bits = detail(t).map((d, i) => i === 0 && late ? `<b style="color:#c0372b">${esc(d)}</b>` : esc(d));
    return `<tr><td style="padding:0 0 8px"><table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="background:#ffffff;border:1px solid #cfd8e0;border-left:5px solid ${late ? "#c0372b" : "#2954a6"};border-radius:10px"><tr><td style="padding:11px 14px"><div style="font-size:15px;font-weight:bold;line-height:1.35;color:#15202b">${esc(t.title)}</div><div style="font-size:13px;line-height:1.4;color:#5b6b78;padding-top:4px">${bits.join(" &middot; ")}</div></td></tr></table></td></tr>`;
  };
  const list = groups.map((g) =>
    (headed ? `<tr><td style="padding:10px 2px 8px;font-size:14px;font-weight:bold;color:#15202b">${esc(g.owner)}</td></tr>` : "") +
    g.tasks.map(card).join("")).join("");
  const p = "font-size:15px;line-height:1.5;color:#15202b;padding:0 2px 14px";
  const html = `<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="background:#f4f6f8;font-family:Helvetica,Arial,sans-serif"><tr><td align="center" style="padding:20px 12px;font-family:Helvetica,Arial,sans-serif"><table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="max-width:600px">` +
    `<tr><td style="${p}">${esc(hello)}</td></tr><tr><td style="${p}">${esc(o.message).replace(/\n/g, "<br>")}</td></tr>` +
    list +
    `<tr><td style="${p};padding-top:8px">Thanks,<br>Paul</td></tr>` +
    `<tr><td style="font-size:13px;line-height:1.5;color:#5b6b78;padding:0 2px">${o.boardLink ? `Just reply to this email, or <a href="${BOARD_URL}" style="color:#2954a6">update the task on the board</a>.` : esc(foot)}</td></tr>` +
    `</table></td></tr></table>`;
  return { text, html };
}
