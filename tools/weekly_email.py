#!/usr/bin/env python3
"""Build the Monday "open action items" email for one person.

Usage: python3 weekly_email.py TASKS_JSON FIRST_NAME YYYY-MM-DD OUT_HTML
TASKS_JSON: array of {title, due_date, status, priority, notes, assignee_name, collaborators}
            containing the open tasks that person owns or co-owns, plus the shared
            Leaders tasks they have NOT yet checked off.
Prints: line 1 = subject, line 2 = plain-text summary. Writes the HTML body to OUT_HTML.
"""
import json, html, datetime, sys
rows=json.load(open(sys.argv[1])); name=sys.argv[2]; today=datetime.date.fromisoformat(sys.argv[3]); out=sys.argv[4]
URL='https://chalmersp-bot.github.io/action-items-board/'
AV=['#e8743b','#2954a6','#2fbf71','#9b59b6','#e84a7a','#16a2b8','#c0872b','#6c5ce7','#d35454','#3d8b6e']
def avc(n):
    h=0
    for ch in n: h=(h*31+ord(ch))&0xffffffff
    return AV[h%len(AV)]
def ini(n): return 'LD' if n=='Leaders' else n[:2].upper()
def fmt(d): x=datetime.date.fromisoformat(d); return x.strftime('%b ')+str(x.day)
rows=[r for r in rows if r.get('status')!='Completed']
for r in rows:
    r['due_date']=(r.get('due_date') or None); r['priority']=r.get('priority') or ''; r['notes']=r.get('notes') or ''
    r['collaborators']=[c for c in (r.get('collaborators') or []) if c and c!=r['assignee_name']]
S={'card':"background:#ffffff;border:1px solid #cfd8e0;border-radius:12px;",
 'tt':"font-size:15px;font-weight:bold;line-height:1.35;color:#15202b;",
 'sb':"font-size:12px;color:#5b6b78;padding-top:3px;",
 'chip':"display:inline-block;padding:4px 9px;border-radius:6px;font-size:12px;font-weight:bold;white-space:nowrap;margin:0 6px 4px 0;",
 'pill':"display:inline-block;padding:4px 12px;border-radius:12px;color:#ffffff;font-size:12px;font-weight:bold;white-space:nowrap;margin:0 6px 4px 0;",
 'pri':"display:inline-block;padding:4px 10px;border-radius:12px;font-size:11px;font-weight:bold;margin:0 6px 4px 0;",
 'av':"display:inline-block;width:28px;height:28px;line-height:28px;border-radius:14px;color:#ffffff;font-size:10px;font-weight:bold;text-align:center;"}
PRI={'High':'background:#fbe4e9;color:#a3263f;','Medium':'background:#fbf0d9;color:#9a6400;','Low':'background:#e7edf2;color:#43586b;'}
def bucket(r):
    d=r['due_date']
    if not d: return 'nodate'
    diff=(datetime.date.fromisoformat(d)-today).days
    return 'overdue' if diff<0 else 'today' if diff==0 else 'tomorrow' if diff==1 else 'week' if diff<=7 else 'later'
ORDER=[('overdue','Overdue'),('today','Due today'),('tomorrow','Due tomorrow'),('week','Next 7 days'),('later','Later'),('nodate','No due date')]
def card(r):
    st=r['status']; d=r['due_date']; who=r['assignee_name']; edge='#cfd8e0'
    if not d: chip=f'<span style="{S["chip"]}border:1px solid #dde4ea;color:#5b6b78;font-weight:normal">No due date</span>'
    else:
        diff=(datetime.date.fromisoformat(d)-today).days
        if diff<0: chip=f'<span style="{S["chip"]}border:1px solid #eab3ad;background:#fbe6e3;color:#c0372b">Overdue &middot; {fmt(d)}</span>'; edge='#c0372b'
        elif diff<=3: chip=f'<span style="{S["chip"]}border:1px solid #e9cf9a;color:#9a6400">Due {fmt(d)}</span>'
        else: chip=f'<span style="{S["chip"]}border:1px solid #dde4ea;color:#15202b">Due {fmt(d)}</span>'
    if st=='In Process' and edge=='#cfd8e0': edge='#f39c12'
    pill=f'<span style="{S["pill"]}background:{"#f39c12" if st=="In Process" else "#4aa8e8"}">{html.escape(st)}</span>'
    pri=f'<span style="{S["pri"]}{PRI[r["priority"]]}">{r["priority"]}</span>' if r['priority'] in PRI else ''
    notes=r['notes'].strip()
    co=r['collaborators']
    if who=='Leaders': owner_line=''
    elif who!=name: owner_line='Owned by <b style="color:#15202b">'+html.escape(who)+'</b>'+(' &middot; also '+html.escape(', '.join(c for c in co if c!=name)) if [c for c in co if c!=name] else '')
    elif co: owner_line='With <b style="color:#15202b">'+html.escape(', '.join(co))+'</b>'
    else: owner_line=''
    ownh=f'<div style="font-size:12px;color:#5b6b78;padding-top:4px">{owner_line}</div>' if owner_line else ''
    subh=(f'<div style="margin-top:10px;padding:8px 10px;background:#f4f6f8;border-radius:8px;font-size:13px;line-height:1.45;color:#33424f">'
          f'<div style="font-size:10px;font-weight:bold;letter-spacing:1px;text-transform:uppercase;color:#5b6b78;padding-bottom:2px">Notes</div>'
          f'{html.escape(notes).replace(chr(10),"<br>")}</div>') if notes else ''
    return (f'<tr><td style="padding:0 0 10px 0"><table width="100%" cellpadding="0" cellspacing="0" style="{S["card"]}border-left:5px solid {edge}"><tr>'
            f'<td valign="top" style="padding:13px 10px 11px 16px"><div style="{S["tt"]}">{html.escape(r["title"])}</div>{ownh}<div style="padding-top:9px">{chip}{pill}{pri}</div>{subh}</td>'
            f'<td width="42" valign="top" align="right" style="padding:12px 14px 0 0"><span style="{S["av"]}background:{avc(who)}">{ini(who)}</span></td></tr></table></td></tr>')
def section(title, subtitle, items, accent):
    o=[f'<tr><td style="padding:22px 2px 4px;font-size:18px;font-weight:bold;color:#15202b;border-bottom:2px solid {accent}">{title} <span style="font-size:13px;font-weight:normal;color:#5b6b78">&nbsp;{subtitle}</span></td></tr>']
    for k,label in ORDER:
        it=[r for r in items if bucket(r)==k]
        if not it: continue
        o.append(f'<tr><td style="padding:14px 2px 8px;font-size:12px;font-weight:bold;letter-spacing:1px;text-transform:uppercase;color:{"#c0372b" if k=="overdue" else "#5b6b78"}">{label} &middot; {len(it)}</td></tr>')
        o+=[card(r) for r in it]
    return o
key=lambda r:(r['due_date'] or '9999', r['title'])
mine=sorted([r for r in rows if r['assignee_name']!='Leaders'],key=key)
lead=sorted([r for r in rows if r['assignee_name']=='Leaders'],key=key)
od=sum(1 for r in mine if bucket(r)=='overdue')
o=['<table width="100%" cellpadding="0" cellspacing="0" style="background:#f4f6f8;font-family:Helvetica,Arial,sans-serif"><tr><td align="center" style="padding:20px 10px;font-family:Helvetica,Arial,sans-serif"><table width="100%" cellpadding="0" cellspacing="0" style="max-width:640px">']
o.append(f'<tr><td style="padding:0 2px 14px"><table width="100%" cellpadding="0" cellspacing="0"><tr><td style="font-size:24px;font-weight:bold;color:#15202b">Action Items Board</td><td align="right" style="font-size:13px;color:#5b6b78">Viewing as <b style="color:#15202b">{html.escape(name)}</b></td></tr></table></td></tr>')
o.append(f'<tr><td style="padding:0 0 12px"><table width="100%" cellpadding="0" cellspacing="0"><tr><td align="center" bgcolor="#2954a6" style="border-radius:12px;background:#2954a6"><a href="{URL}" target="_blank" style="display:block;padding:14px 16px;font-size:16px;font-weight:bold;color:#ffffff;text-decoration:none;text-align:center">Go To: Action Item Board</a></td></tr></table></td></tr>')
summ=(f'{len(mine)} task{"s"*(len(mine)!=1)} you own or share' if mine else 'No open tasks of your own')+(f' &middot; <b style="color:#c0372b">{od} overdue</b>' if od else '')+(f' &middot; {len(lead)} shared leader task{"s"*(len(lead)!=1)}' if lead else '')
o.append(f'<tr><td style="padding:0 2px;font-size:13px;color:#5b6b78">{summ}</td></tr>')
if mine: o+=section('Your tasks', f'{len(mine)} you own or co-own', mine, '#2954a6')
if lead: o+=section('Shared with all leaders', f'{len(lead)} for every leader', lead, '#d35454')
o.append('<tr><td style="padding:14px 2px 0;font-size:12px;color:#5b6b78">Sent every Monday from the Action Items Board. Update tasks on the board; completed tasks drop off next week&rsquo;s email.</td></tr></table></td></tr></table>')
open(out,'w').write(''.join(o))
monday=today-datetime.timedelta(days=today.weekday())
print(f'Your open action items - week of {monday.strftime("%b")} {monday.day}')
print(f'{name}, you have {len(mine)} open task(s) you own or co-own ({od} overdue) and {len(lead)} shared leader task(s). Open the Action Items Board: {URL}')
