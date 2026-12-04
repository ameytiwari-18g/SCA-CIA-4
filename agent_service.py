"""LangGraph + Ollama crude procurement agent, served over HTTP for n8n.
Run: python agent_service.py      (Ollama must be running)"""
import csv, json, os, urllib.request, datetime as dt
from html import escape
from typing import TypedDict
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from langgraph.graph import StateGraph, START, END

HERE = os.path.dirname(os.path.abspath(__file__))
OLLAMA = os.getenv("OLLAMA_URL", "http://127.0.0.1:11434/api/chat")
MODEL = os.getenv("OLLAMA_MODEL", "llama3.2:3b")
read = lambda n: list(csv.DictReader(open(os.path.join(HERE, n), encoding="utf-8")))

class S(TypedDict, total=False):
    as_of_date: str; blocked_routes: list; kpis: list; at_risk: list; candidates: list
    plan: dict; errors: str; attempts: int; llm_status: str; email_subject: str; email_html: str

def compute_kpis(s: S):
    rows = read("crude_operations.csv")
    day = s.get("as_of_date") or max(r["date"] for r in rows)
    start = (dt.date.fromisoformat(day) - dt.timedelta(29)).isoformat()
    window = [r for r in rows if start <= r["date"] <= day]
    kpis = []
    for ref in sorted({r["refinery"] for r in window}):
        w = [r for r in window if r["refinery"] == ref]
        last = max(w, key=lambda r: r["date"])
        use = sum(float(r["throughput_kt"]) for r in w) / len(w)
        inv = float(last["closing_inventory_kt"])
        cover = inv / use
        status = "CRITICAL" if cover < 12 else "WATCH" if cover < 16 else "OK"
        kpis.append(dict(refinery=ref, inventory_kt=round(inv), daily_use_kt=round(use, 1),
            days_of_cover=round(cover, 1), status=status,
            on_time_pct=round(100 * sum(int(r["on_time_flag"]) for r in w) / len(w), 1),
            shortfall_kt=round(max(0, 18 * use - inv))))   # restore to 18 days of cover
    if not kpis:
        raise ValueError("No data for that date")
    return {"as_of_date": day, "kpis": kpis, "at_risk": [k for k in kpis if k["status"] != "OK"], "attempts": 0, "errors": ""}

def rank_suppliers(s: S):
    blocked = set(s.get("blocked_routes") or [])
    c = [x for x in read("suppliers.csv") if x["route"] not in blocked]
    for x in c:
        cost = float(x["premium_usd_bbl"]) + float(x["freight_usd_bbl"])
        x["cost_adder"] = round(cost, 2)
        x["score"] = round(0.30 * float(x["on_time_pct"]) + 0.25 * (100 - float(x["geo_risk_score"]))
            + 0.20 * max(0, 100 - 10 * cost) + 0.20 * max(0, 100 - 2 * float(x["lead_time_days"]))
            + 0.05 * (100 - 20 * float(x["quality_reject_pct"])), 1)
    return {"candidates": sorted(c, key=lambda x: -x["score"])}

def allowed(s, r):
    """Suppliers that can arrive before stock runs out; if none can, all unblocked suppliers."""
    ok = [x["supplier_id"] for x in s["candidates"] if int(x["lead_time_days"]) < r["days_of_cover"]]
    return ok or [x["supplier_id"] for x in s["candidates"]]

def llm_decide(s: S):
    risk = [{**{k: r[k] for k in ("refinery", "status", "days_of_cover", "shortfall_kt")}, "allowed_supplier_ids": allowed(s, r)} for r in s["at_risk"]]
    sups = [{k: x[k] for k in ("supplier_id", "country", "route", "lead_time_days", "score", "cost_adder", "max_kt_per_order")} for x in s["candidates"]]
    prompt = f"""You are a crude oil procurement manager at an Indian refiner.
At-risk refineries: {json.dumps(risk)}
Available suppliers (higher score is better): {json.dumps(sups)}
Blocked routes: {s.get('blocked_routes') or 'none'}
For EVERY at-risk refinery choose one supplier_id from that refinery's allowed_supplier_ids. Weigh lead time against days_of_cover.
Return only JSON: {{"orders":[{{"refinery":"","supplier_id":"","reason":""}}],"summary":"","recommendations":["","",""]}}
{('Fix this error from your last answer: ' + s['errors']) if s.get('errors') else ''}"""
    body = json.dumps({"model": MODEL, "stream": False, "format": "json", "options": {"temperature": 0.1},
                       "messages": [{"role": "user", "content": prompt}]}).encode()
    try:
        with urllib.request.urlopen(urllib.request.Request(OLLAMA, body, {"Content-Type": "application/json"}), timeout=240) as r:
            plan = json.loads(json.load(r)["message"]["content"])
        return {"plan": plan, "attempts": s["attempts"] + 1, "llm_status": f"Ollama {MODEL}"}
    except Exception as e:
        return {"plan": {}, "attempts": s["attempts"] + 1, "llm_status": f"LLM failed: {e}"}

def validate(s: S):
    ids = {x["supplier_id"] for x in s["candidates"]}
    need = {r["refinery"] for r in s["at_risk"]}
    try:
        orders = s["plan"]["orders"]
        got = {o["refinery"] for o in orders}
        bad = [o["supplier_id"] for o in orders if o["supplier_id"] not in ids]
        if got != need or len(orders) != len(need) or bad:
            return {"errors": f"orders must cover exactly {sorted(need)} once each using ids {sorted(ids)}"}
        late = [f'{o["refinery"]}: use one of {allowed(s, r)}' for o in orders for r in s["at_risk"]
                if r["refinery"] == o["refinery"] and o["supplier_id"] not in allowed(s, r)]
        return {"errors": "; ".join(late)}
    except Exception:
        return {"errors": "response was not in the required JSON shape"}

def fallback(s: S):
    pick = lambda r: next(x["supplier_id"] for x in s["candidates"] if x["supplier_id"] in allowed(s, r))
    return {"errors": "", "llm_status": f"RULE-BASED FALLBACK ({s['llm_status']})", "plan": {
        "orders": [{"refinery": r["refinery"], "supplier_id": pick(r), "reason": "Highest weighted supplier score"} for r in s["at_risk"]],
        "summary": "The LLM output was unavailable or failed validation, so the scoring rule was applied.",
        "recommendations": ["Review these orders manually before release."]}}

def compose(s: S):
    sup = {x["supplier_id"]: x for x in s["candidates"]}
    short = {r["refinery"]: r for r in s["at_risk"]}
    p = s.get("plan") or {}
    rows = ""
    for o in p.get("orders", []):
        r, x = short[o["refinery"]], sup[o["supplier_id"]]
        qty = min(r["shortfall_kt"], int(x["max_kt_per_order"]))
        o.update(quantity_kt=qty, lead_time_days=int(x["lead_time_days"]), country=x["country"],
                 arrives_before_stockout=int(x["lead_time_days"]) < r["days_of_cover"],
                 uncovered_kt=r["shortfall_kt"] - qty)
        rows += "<tr>" + "".join(f"<td>{escape(str(v))}</td>" for v in [r["refinery"], r["status"], r["days_of_cover"], x["country"],
            qty, o["uncovered_kt"], x["lead_time_days"], "Yes" if o["arrives_before_stockout"] else "NO - arrange bridge stock", f"Score {x['score']}; lead {x['lead_time_days']}d vs cover {r['days_of_cover']}d"]) + "</tr>"
    crit = sum(r["status"] == "CRITICAL" for r in s["at_risk"])
    subject = f"Crude alert {s['as_of_date']}: {crit} critical, {len(s['at_risk']) - crit} watch"
    html = (f"<h2>{escape(subject)}</h2><p>{escape(str(p.get('summary', 'All refineries have 16+ days of cover.')))}</p>"
        + ("<table border=1 cellpadding=5><tr><th>Refinery</th><th>Status</th><th>Days cover</th><th>Source</th><th>Order kt</th>"
           f"<th>Uncovered kt</th><th>Lead days</th><th>In time?</th><th>Reason</th></tr>{rows}</table>" if rows else "")
        + "<ul>" + "".join(f"<li>{escape(str(x))}</li>" for x in p.get("recommendations", [])) + "</ul>"
        + f"<p><i>Decision source: {escape(s.get('llm_status', 'no LLM call needed'))}. Simulated data. Draft only: human approval required.</i></p>")
    new = not os.path.exists(os.path.join(HERE, "action_log.csv"))
    with open(os.path.join(HERE, "action_log.csv"), "a", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        if new: w.writerow(["run_time", "as_of_date", "blocked_routes", "at_risk", "decision_source"])
        w.writerow([dt.datetime.now().isoformat(timespec="seconds"), s["as_of_date"], "|".join(s.get("blocked_routes") or []), len(s["at_risk"]), s.get("llm_status", "none")])
    return {"email_subject": subject, "email_html": html, "plan": p}

g = StateGraph(S)
for f in (compute_kpis, rank_suppliers, llm_decide, validate, fallback, compose):
    g.add_node(f.__name__, f)
g.add_edge(START, "compute_kpis")
g.add_conditional_edges("compute_kpis", lambda s: "rank_suppliers" if s["at_risk"] else "compose", ["rank_suppliers", "compose"])
g.add_edge("rank_suppliers", "llm_decide")
g.add_edge("llm_decide", "validate")
g.add_conditional_edges("validate", lambda s: "compose" if not s["errors"] else "llm_decide" if s["attempts"] < 2 else "fallback",
                        ["compose", "llm_decide", "fallback"])
g.add_edge("fallback", "compose")
g.add_edge("compose", END)
graph = g.compile()

class H(BaseHTTPRequestHandler):
    def do_POST(self):
        try:
            if self.path != "/analyze": raise ValueError("Use POST /analyze")
            q = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))) or "{}")
            b = q.get("blocked_routes") or []
            out = graph.invoke({"as_of_date": q.get("as_of_date") or "", "blocked_routes": [b] if isinstance(b, str) else b})
            res, code = {k: out.get(k) for k in ("as_of_date", "kpis", "plan", "llm_status", "email_subject", "email_html")}, 200
            res["alert_required"] = bool(out["at_risk"])
        except Exception as e:
            res, code = {"error": str(e)}, 400
        data = json.dumps(res).encode()
        self.send_response(code); self.send_header("Content-Type", "application/json"); self.end_headers(); self.wfile.write(data)

if __name__ == "__main__":
    print(f"Agent on http://127.0.0.1:8000/analyze  model={MODEL}")
    ThreadingHTTPServer(("127.0.0.1", 8000), H).serve_forever()
