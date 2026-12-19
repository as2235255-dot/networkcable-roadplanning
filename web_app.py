"""Loopback-only browser interface for headless environments.

Run with ``python web_app.py`` and open http://127.0.0.1:8765.
The desktop Tkinter interface remains available via ``python main.py``.
"""

from __future__ import annotations

import hmac
from http.cookies import CookieError, SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from dataclasses import asdict
import json
import os
from pathlib import Path
import secrets
import sys
from threading import Lock
from time import perf_counter
import time
from typing import Any
from urllib.parse import parse_qs, urlparse

import psycopg

from analysis.benchmark import benchmark_node_counts
from analysis.metrics import calculate_domain_cost, savings_report
from core.generator import generate_random_graph
from core.graph import Graph, Node
from core.kruskal import Kruskal
from core.prim import Prim
from data.postgres_storage import DEFAULT_DATABASE_URL, PostgresStore
from data.storage import graph_from_csv, graph_from_dict, graph_to_csv, graph_to_dict, load_json

HOST = os.getenv("PLANNER_HOST", "127.0.0.1")
PORT = int(os.getenv("PLANNER_PORT", "8765"))
DEMO_LOGIN_EMAIL = os.getenv("DEMO_LOGIN_EMAIL", "demo@planner.local")
DEMO_LOGIN_PASSWORD = os.getenv("DEMO_LOGIN_PASSWORD", "planner-demo")
SESSION_TTL_SECONDS = 8 * 60 * 60


class DemoLoginSessions:
    """Keep short-lived local demo sessions in memory."""

    def __init__(self) -> None:
        self._lock = Lock()
        self._sessions: dict[str, tuple[str, float]] = {}

    def create(self, email: str) -> str:
        token = secrets.token_urlsafe(32)
        expires_at = time.time() + SESSION_TTL_SECONDS
        with self._lock:
            self._sessions = {
                session: data
                for session, data in self._sessions.items()
                if data[1] > time.time()
            }
            self._sessions[token] = (email, expires_at)
        return token

    def get_email(self, token: str | None) -> str | None:
        if token is None:
            return None
        with self._lock:
            session = self._sessions.get(token)
            if session is None:
                return None
            email, expires_at = session
            if expires_at <= time.time():
                del self._sessions[token]
                return None
            return email

    def revoke(self, token: str | None) -> None:
        if token is not None:
            with self._lock:
                self._sessions.pop(token, None)


LOGIN_SESSIONS = DemoLoginSessions()


class PlannerMetrics:
    """Small Prometheus text exporter for the planner service."""

    _buckets = (0.01, 0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0)

    def __init__(self) -> None:
        self._lock = Lock()
        self._requests: dict[tuple[str, str, int], int] = {}
        self._durations: dict[tuple[str, str], list[float]] = {}
        self._algorithms: dict[str, int] = {}
        self._node_count = 0
        self._edge_count = 0
        self._database_up = 0

    @staticmethod
    def _route(path: str) -> str:
        known_routes = {
            "/",
            "/planner",
            "/dashboard",
            "/history",
            "/about",
            "/api-docs",
            "/monitoring",
            "/metrics",
            "/api/login",
            "/api/logout",
            "/api/session",
            "/api/health",
            "/api/graph",
            "/api/export/csv",
            "/api/history",
            "/api/node",
            "/api/edge",
            "/api/remove-node",
            "/api/remove-edge",
            "/api/sample",
            "/api/graph/import",
            "/api/graph/import-csv",
            "/api/random",
            "/api/run",
            "/api/compare",
            "/api/benchmark",
        }
        return path if path in known_routes else "other"

    def observe_request(
        self, method: str, path: str, status: int, duration_seconds: float
    ) -> None:
        key = (method if method in {"GET", "POST"} else "OTHER", self._route(path), status)
        duration_key = (key[0], key[1])
        with self._lock:
            self._requests[key] = self._requests.get(key, 0) + 1
            samples = self._durations.setdefault(
                duration_key, [0.0, 0.0, *([0] * len(self._buckets))]
            )
            samples[0] += 1
            samples[1] += duration_seconds
            for index, boundary in enumerate(self._buckets):
                if duration_seconds <= boundary:
                    samples[index + 2] += 1

    def set_graph_size(self, node_count: int, edge_count: int) -> None:
        with self._lock:
            self._node_count = node_count
            self._edge_count = edge_count

    def set_database_up(self, is_up: bool) -> None:
        with self._lock:
            self._database_up = int(is_up)

    def record_algorithm(self, algorithm: str) -> None:
        with self._lock:
            self._algorithms[algorithm] = self._algorithms.get(algorithm, 0) + 1

    def render(self) -> str:
        with self._lock:
            requests = dict(self._requests)
            durations = {key: values.copy() for key, values in self._durations.items()}
            algorithms = dict(self._algorithms)
            node_count = self._node_count
            edge_count = self._edge_count
            database_up = self._database_up

        lines = [
            "# HELP planner_http_requests_total Total HTTP requests handled.",
            "# TYPE planner_http_requests_total counter",
        ]
        for (method, route, status), count in sorted(requests.items()):
            lines.append(
                f'planner_http_requests_total{{method="{method}",route="{route}",status="{status}"}} {count}'
            )
        lines.extend(
            [
                "# HELP planner_http_request_duration_seconds HTTP request duration.",
                "# TYPE planner_http_request_duration_seconds histogram",
            ]
        )
        for (method, route), values in sorted(durations.items()):
            for index, boundary in enumerate(self._buckets):
                lines.append(
                    f'planner_http_request_duration_seconds_bucket{{method="{method}",route="{route}",le="{boundary:g}"}} {int(values[index + 2])}'
                )
            lines.append(
                f'planner_http_request_duration_seconds_bucket{{method="{method}",route="{route}",le="+Inf"}} {int(values[0])}'
            )
            lines.append(
                f'planner_http_request_duration_seconds_sum{{method="{method}",route="{route}"}} {values[1]:.9g}'
            )
            lines.append(
                f'planner_http_request_duration_seconds_count{{method="{method}",route="{route}"}} {int(values[0])}'
            )
        lines.extend(
            [
                "# HELP planner_algorithm_runs_total Successful MST algorithm runs.",
                "# TYPE planner_algorithm_runs_total counter",
            ]
        )
        for algorithm, count in sorted(algorithms.items()):
            lines.append(
                f'planner_algorithm_runs_total{{algorithm="{algorithm}"}} {count}'
            )
        lines.extend(
            [
                "# HELP planner_graph_nodes Current number of graph nodes.",
                "# TYPE planner_graph_nodes gauge",
                f"planner_graph_nodes {node_count}",
                "# HELP planner_graph_edges Current number of graph edges.",
                "# TYPE planner_graph_edges gauge",
                f"planner_graph_edges {edge_count}",
                "# HELP planner_database_up PostgreSQL availability (1=up, 0=down).",
                "# TYPE planner_database_up gauge",
                f"planner_database_up {database_up}",
            ]
        )
        return "\n".join(lines) + "\n"


METRICS = PlannerMetrics()

SITE_NAV = """
<nav class="site-nav" aria-label="Main navigation">
  <a href="/welcome">Home</a><a href="/dashboard">My workspace</a>
  <a href="/planner">Planner</a>
  <a href="/history">Run history</a>
  <a href="/about">About</a><a href="/api-docs">API</a>
  <a href="/monitoring">Monitoring</a>
  <span id="sessionUser" class="session-user" aria-live="polite"></span>
  <button id="signOut" class="nav-logout" type="button">Sign out</button>
</nav>
<script>
fetch('/api/session').then(response=>response.ok?response.json():null).then(session=>{
  if(session)document.getElementById('sessionUser').textContent=session.email;
}).catch(()=>{});
document.getElementById('signOut').addEventListener('click',async()=>{
  const button=document.getElementById('signOut'),user=document.getElementById('sessionUser');
  button.disabled=true;
  try{
    const response=await fetch('/api/logout',{method:'POST',headers:{'Content-Type':'application/json'},body:'{}'});
    if(!response.ok)throw Error('Please try signing out again.');
    window.location.assign('/login');
  }catch(error){user.textContent=error.message;button.disabled=false;}
});
</script>
"""

STATIC_PAGE_STYLE = """
<style>
*{box-sizing:border-box}body{margin:0;background:#101018;color:#eeeaf7;font:16px system-ui,sans-serif}
header{padding:18px max(20px,calc((100vw - 1100px)/2));background:#0d0d16;border-bottom:1px solid #514176}
header h1{margin:0 0 12px;font-size:22px}.site-nav{display:flex;flex-wrap:wrap;gap:8px}
.site-nav a,.button{color:#fff;background:#6544a6;padding:8px 12px;border-radius:6px;text-decoration:none}
.site-nav .session-user{align-self:center;margin-left:auto;color:#d9ccff}
.site-nav .nav-logout{background:#30234a;color:#eeeaf7}
main{max-width:1100px;margin:32px auto;padding:0 20px}section,.card{background:#191923;border:1px solid #514176;border-radius:10px;padding:20px;margin:14px 0}
h2{color:#d9ccff}a{color:#c4a9ff}button{background:#6544a6;color:#fff;border:0;border-radius:5px;padding:8px 12px}
table{border-collapse:collapse;width:100%;margin-top:12px}th,td{text-align:left;padding:9px;border-bottom:1px solid #383047}
.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(210px,1fr));gap:14px}.value{font-size:1.6rem;font-weight:700}
.muted{color:#b5aac6}pre,code{background:#111119;padding:3px 6px;border-radius:4px}pre{padding:14px;overflow:auto}
</style>
"""


def static_page(title: str, body: str) -> str:
    """Wrap a static page body in the shared site navigation and layout."""
    return (
        "<!doctype html><html lang=\"en\"><head><meta charset=\"utf-8\">"
        '<meta name="viewport" content="width=device-width, initial-scale=1">'
        f"<title>{title} · Network Planner</title>{STATIC_PAGE_STYLE}</head><body>"
        f"<header><h1>Network Cable / Road Planner</h1>{SITE_NAV}</header>"
        f"<main>{body}</main></body></html>"
    )


LOGIN_PAGE = """<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Sign in · Network Planner</title>
<style>
*{box-sizing:border-box}body{margin:0;min-height:100vh;display:grid;place-items:center;
background:radial-gradient(circle at 20% 20%,#2b1f45,#101018 55%);color:#eeeaf7;
font:16px system-ui,sans-serif}.login{width:min(92vw,440px);padding:32px;
background:#191923;border:1px solid #514176;border-radius:14px;box-shadow:0 20px 70px #0008}
h1{font-size:1.55rem;margin:0 0 8px}p{color:#b5aac6;line-height:1.5}
label{display:block;margin:18px 0 6px}input{width:100%;padding:12px;border-radius:7px;
border:1px solid #6d5b87;background:#101018;color:#fff;font:inherit}
input:focus{outline:2px solid #a78bfa}button{width:100%;margin-top:22px;padding:12px;
background:#7956bd;color:white;border:0;border-radius:7px;font:inherit;font-weight:650;cursor:pointer}
button:disabled{opacity:.6;cursor:wait}.error{min-height:1.5em;color:#ff9797}
.eyebrow{color:#c4a9ff;text-transform:uppercase;letter-spacing:.12em;font-size:.75rem}
</style></head><body><main class="login">
<p class="eyebrow">Network Cable / Road Planner</p>
<h1>Welcome back</h1>
<p>Sign in to design a network, compare lower-cost routes, and continue where your planning data is saved.</p>
<form id="loginForm">
  <label for="email">Demo account email</label>
  <input id="email" name="email" type="email" autocomplete="username" required autofocus>
  <label for="password">Password</label>
  <input id="password" name="password" type="password" autocomplete="current-password" required>
  <p id="loginError" class="error" role="alert" aria-live="polite"></p>
  <button id="loginButton" type="submit">Enter your workspace</button>
</form>
<p>Local demo access only. Credentials are configured for this installation.</p>
<script>
document.getElementById('loginForm').addEventListener('submit',async event=>{
  event.preventDefault();
  const button=document.getElementById('loginButton'),error=document.getElementById('loginError');
  button.disabled=true;error.textContent='';
  try{
    const response=await fetch('/api/login',{method:'POST',headers:{'Content-Type':'application/json'},
      body:JSON.stringify({email:document.getElementById('email').value,
        password:document.getElementById('password').value})});
    const result=await response.json();
    if(!response.ok)throw Error(result.error||'Unable to sign in.');
    window.location.assign('/dashboard');
  }catch(e){error.textContent=e.message;button.disabled=false;}
});
</script></main></body></html>"""


STATIC_PAGES = {
    "/welcome": static_page(
        "Home",
        """
        <section><p class="muted">Your network planning workspace</p>
        <h2>Plan a reliable, lower-cost network.</h2>
        <p>Start by adding locations and possible links. The planner compares complete network designs and saves your work automatically.</p>
        <p><a class="button" href="/planner">Continue planning</a>
        <a class="button" href="/history">Review saved results</a></p></section>
        <div class="grid">
          <section><h2>Design</h2><p>Create locations, roads, and cable connections with cost and terrain penalties.</p></section>
          <section><h2>Optimize</h2><p>Compare both minimum-spanning-forest algorithms with step logs and benchmark data.</p></section>
          <section><h2>Observe</h2><p>Inspect saved runs and scrape service metrics from the Prometheus endpoint.</p></section>
        </div>
        """,
    ),
    "/dashboard": static_page(
        "Dashboard",
        """
        <h2>Your planning workspace</h2>
        <p id="welcomeMessage" class="muted">Loading your saved workspace…</p>
        <section><h3>What would you like to do?</h3>
        <p><a class="button" href="/planner">Open network planner</a>
        <a class="button" href="/history">View past comparisons</a></p></section>
        <h2>Your network at a glance</h2><p class="muted">Current plan and saved results.</p>
        <div class="grid"><section><div>Database</div><div class="value" id="db">Checking…</div></section>
        <section><div>Graph locations</div><div class="value" id="nodes">—</div></section>
        <section><div>Graph connections</div><div class="value" id="edges">—</div></section>
        <section><div>Latest saved run</div><div class="value" id="latest">—</div></section></div>
        <p id="dashboardError" class="muted"></p>
        <script>
        Promise.all([fetch('/api/session'),fetch('/api/health'),fetch('/api/graph'),fetch('/api/history?limit=1')])
          .then(async responses=>{if(responses.some(r=>!r.ok))throw Error('One or more backend services are unavailable.');
            const [session,health,graph,runs]=await Promise.all(responses.map(r=>r.json()));
            document.getElementById('welcomeMessage').textContent=`Welcome, ${session.email}. Your latest network is ready.`;
            document.getElementById('db').textContent=health.database;
            document.getElementById('nodes').textContent=graph.nodes.length;
            document.getElementById('edges').textContent=graph.edges.length;
            document.getElementById('latest').textContent=runs.length?`${runs[0].algorithm} · ${Number(runs[0].total_cost).toFixed(2)}`:'No runs yet';
          }).catch(e=>{document.getElementById('db').textContent='Unavailable';
            document.getElementById('dashboardError').textContent=e.message;});
        </script>
        """,
    ),
    "/history": static_page(
        "Run history",
        """
        <h2>Saved algorithm runs</h2><p class="muted">Records are read from PostgreSQL.</p>
        <p><button id="refreshHistory">Refresh</button></p><p id="historyError" class="muted"></p>
        <table><thead><tr><th>Run</th><th>Algorithm</th><th>Cost</th><th>Nodes / links</th><th>Components</th><th>Created</th></tr></thead>
        <tbody id="historyRows"></tbody></table>
        <script>
        const esc=s=>String(s).replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
        async function loadHistory(){try{const r=await fetch('/api/history?limit=100');if(!r.ok)throw Error('Could not load PostgreSQL run history.');
          const rows=await r.json();document.getElementById('historyRows').innerHTML=rows.map(x=>
            `<tr><td>#${x.id}</td><td>${esc(x.algorithm)}</td><td>${Number(x.total_cost).toFixed(2)}</td>
            <td>${x.node_count} / ${x.edge_count}</td><td>${x.component_count}</td>
            <td>${esc(new Date(x.created_at).toLocaleString())}</td></tr>`).join('');
          document.getElementById('historyError').textContent=rows.length?'':'No algorithm runs have been saved yet.';
        }catch(e){document.getElementById('historyError').textContent=e.message;}}
        document.getElementById('refreshHistory').addEventListener('click',loadHistory);loadHistory();
        </script>
        """,
    ),
    "/about": static_page(
        "About",
        """
        <h2>About the planner</h2>
        <section><p>This application helps explore cable and road network layouts by modeling locations as vertices and candidate connections as weighted edges.</p>
        <h3>Optimization</h3><p>Prim grows a minimum-cost network from a starting location. Kruskal sorts available connections and joins components without forming cycles. Both return a minimum spanning forest when the graph is disconnected.</p>
        <h3>Application flow</h3><p>Browser pages call the Python HTTP API; shared graph and algorithm modules perform validation and optimization; PostgreSQL stores the current graph and run history.</p>
        <h3>Persistence</h3><p>Graph changes and run records are held in PostgreSQL's named Docker volume. JSON and CSV import/export are available in the planner.</p></section>
        """,
    ),
    "/api-docs": static_page(
        "API reference",
        """
        <h2>HTTP API reference</h2><p>JSON endpoints share the web application and PostgreSQL store.</p>
        <table><thead><tr><th>Method / endpoint</th><th>Purpose</th></tr></thead><tbody>
        <tr><td><code>POST /api/login</code>, <code>/api/logout</code></td><td>Sign in with the configured demo account or end a session</td></tr>
        <tr><td><code>GET /api/session</code></td><td>Read the signed-in demo account</td></tr>
        <tr><td><code>GET /api/health</code></td><td>PostgreSQL connectivity check</td></tr>
        <tr><td><code>GET /api/graph</code></td><td>Read active nodes and connections</td></tr>
        <tr><td><code>POST /api/node</code>, <code>/api/edge</code></td><td>Add a location or connection</td></tr>
        <tr><td><code>POST /api/remove-node</code>, <code>/api/remove-edge</code></td><td>Remove graph data</td></tr>
        <tr><td><code>POST /api/run</code>, <code>/api/compare</code></td><td>Run or compare MST algorithms; persist results</td></tr>
        <tr><td><code>GET /api/history?limit=20</code></td><td>Read recent persisted runs (limit 1–100)</td></tr>
        <tr><td><code>POST /api/random</code>, <code>/api/benchmark</code></td><td>Generate a graph or benchmark algorithms</td></tr>
        <tr><td><code>POST /api/graph/import</code>, <code>/api/graph/import-csv</code></td><td>Import graph JSON or CSV</td></tr>
        <tr><td><code>GET /api/export/csv</code></td><td>Export graph as CSV</td></tr></tbody></table>
        """,
    ),
    "/monitoring": static_page(
        "Monitoring",
        """
        <h2>Service observability</h2><p>The planner exposes Prometheus text metrics at
        <a href="/metrics"><code>/metrics</code></a>. Metrics cover HTTP request counts and latency, algorithm runs,
        current graph size, and PostgreSQL availability.</p>
        <section><h3>Prometheus UI</h3><p>When started with Docker Compose, open
        <a href="http://localhost:19090">http://localhost:19090</a> and query
        <code>planner_http_requests_total</code>, <code>planner_algorithm_runs_total</code>,
        or <code>planner_database_up</code>.</p>
        <p>Prometheus is optional for using the planner; this page and the metrics endpoint remain available without it.</p></section>
        """,
    ),
}

PAGE = r"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Network Cable / Road Planner</title>
<style>
/* From Uiverse.io by Novaxlo - https://uiverse.io/Novaxlo/rotten-lionfish-4
   MIT License, Copyright (c) Novaxlo (Novaxlo) */
/* From Uiverse.io by Pankaj-Meharchandani - https://uiverse.io/Pankaj-Meharchandani/tiny-puma-82
   MIT License, Copyright (c) Lakshay-art (Lakshay Gupta), Pankaj-Meharchandani (Pankaj Meharchandani) */
/* From Uiverse.io by ommanav_2060 - https://uiverse.io/ommanav_2060/pretty-cougar-78
   MIT License, Copyright (c) ommanav_2060 (Om Manav) */
/* From Uiverse.io by Yaya12085 - https://uiverse.io/Yaya12085/stupid-starfish-12
   MIT License, Copyright (c) Yaya12085 (Yaya Mohamed) */
*{box-sizing:border-box}
body{font:15px system-ui,sans-serif;margin:0;background:transparent;color:#eeeaf7}
.planner-radar-pattern{position:fixed;inset:0;background-color:#09090b;background-image:linear-gradient(rgba(139,92,246,.1) .1em,transparent .1em),linear-gradient(90deg,rgba(139,92,246,.1) .1em,transparent .1em);background-size:3em 3em;overflow:hidden;z-index:0}
.planner-radar-pattern::before{content:"";position:absolute;top:50%;left:50%;width:150vw;height:150vh;transform:translate(-50%,-50%);background:repeating-radial-gradient(circle,transparent 0,transparent 2.9em,rgba(139,92,246,.2) 3em);z-index:1}
.planner-radar-pattern::after{content:"";position:absolute;top:50%;left:50%;width:40em;height:40em;margin-top:-20em;margin-left:-20em;border-radius:50%;background:conic-gradient(from 0deg,transparent 75%,rgba(139,92,246,.5) 100%);animation:planner-radar-spin 4s linear infinite;z-index:2}
.planner-radar-center{position:absolute;top:50%;left:50%;width:1em;height:1em;transform:translate(-50%,-50%);background:#a78bfa;border-radius:50%;z-index:3;animation:planner-pulse-dot 2s ease-in-out infinite}
@keyframes planner-radar-spin{from{transform:rotate(0deg)}to{transform:rotate(360deg)}}
@keyframes planner-pulse-dot{0%,100%{box-shadow:0 0 .8em .2em rgba(139,92,246,.6)}50%{box-shadow:0 0 2em .5em rgba(139,92,246,1)}}
header{position:relative;z-index:1;background:rgba(13,13,22,.86);color:white;padding:16px 24px;border-bottom:1px solid rgba(167,139,250,.35);backdrop-filter:blur(8px)}
.site-nav{display:flex;flex-wrap:wrap;gap:8px;margin-top:12px}.site-nav a{color:#eeeaf7;background:#30234a;padding:6px 10px;border-radius:5px;text-decoration:none}
main{position:relative;z-index:1;max-width:1250px;margin:18px auto;padding:0 16px;display:grid;grid-template-columns:1.5fr 1fr;gap:16px}
section{background:rgba(19,19,29,.92);border:1px solid rgba(167,139,250,.3);border-radius:8px;padding:14px;box-shadow:0 12px 30px #0005}
h1{font-size:21px;margin:0}h2{font-size:17px;margin:0 0 12px;color:#d9ccff}
#graph{width:100%;height:520px;background:#101018;border:1px solid #514176;border-radius:5px}
label{display:inline-block;margin:4px 8px 4px 0}
.planner-value-input,select{padding:8px 10px;border:1px solid #8e6eac;border-radius:7px;background:#f2e2c4;color:#3a2e20;max-width:100%}
.planner-value-input:focus,select:focus{outline:2px solid #a78bfa;outline-offset:1px}
button{background:#6544a6;color:white;border:0;border-radius:5px;padding:8px 11px;cursor:pointer;margin:3px}
button:hover{background:#7956bd}button:disabled{opacity:.6;cursor:wait}
fieldset{border:0;padding:0;margin:6px 0}table{border-collapse:collapse;width:100%;margin-top:8px}
th,td{text-align:left;padding:6px;border-bottom:1px solid #383047}
pre{white-space:pre-wrap;max-height:230px;overflow:auto;background:#111119;padding:8px;border-radius:5px;color:#ded6ec}
.muted{color:#b5aac6}.error{color:#ff9797}.node{fill:#6344a4;stroke:#e8ddff;stroke-width:2}.chosen{stroke:#f3a712;stroke-width:5}
.planner-search-grid{height:100%;width:100%;background-image:linear-gradient(to right,#4d4030 1px,transparent 1px),linear-gradient(to bottom,#4d4030 1px,transparent 1px);background-size:1rem 1rem;background-position:center;position:absolute;inset:0;z-index:-1;filter:blur(1px)}
.planner-search-shell{position:relative;display:flex;align-items:center;justify-content:center;max-width:354px;height:76px;margin:10px auto 16px}
.planner-search-layer{height:70px;width:min(100%,314px);position:absolute;overflow:hidden;z-index:-1;border-radius:12px;filter:blur(3px)}
.planner-search-white{height:63px;width:min(100%,307px);border-radius:10px;filter:blur(2px)}
.planner-search-border{height:59px;width:min(100%,303px);border-radius:11px;filter:blur(.5px)}
.planner-search-dark{height:65px;width:min(100%,312px)}
.planner-search-layer::before{content:"";position:absolute;top:50%;left:50%;width:600px;height:600px;transform:translate(-50%,-50%) rotate(82deg);background-repeat:no-repeat;background-image:conic-gradient(transparent,#725d4a,transparent 10%,transparent 50%,#d16e5a,transparent 60%);transition:all 2s}
.planner-search-white::before{transform:translate(-50%,-50%) rotate(83deg);filter:brightness(1.4);background-image:conic-gradient(transparent,#dcb483,transparent 8%,transparent 50%,#d16e5a,transparent 58%)}
.planner-search-border::before{transform:translate(-50%,-50%) rotate(70deg);filter:brightness(1.3);background-image:conic-gradient(#3a2e20,#c98f65 5%,#3a2e20 14%,#3a2e20 50%,#f28e8e 60%,#3a2e20 64%)}
.planner-search-glow{height:130px;width:min(100%,354px);filter:blur(30px);opacity:.4}
.planner-search-glow::before{width:999px;height:999px;transform:translate(-50%,-50%) rotate(60deg);background-image:conic-gradient(#000,#c98f65 5%,#000 38%,#000 50%,#f28e8e 60%,#000 87%)}
.planner-search-shell:focus-within .planner-search-dark::before,.planner-search-shell:hover .planner-search-dark::before{transform:translate(-50%,-50%) rotate(262deg);transition:all 4s}
.planner-search-shell:focus-within .planner-search-glow::before,.planner-search-shell:hover .planner-search-glow::before{transform:translate(-50%,-50%) rotate(240deg);transition:all 4s}
.planner-search-shell:focus-within .planner-search-white::before,.planner-search-shell:hover .planner-search-white::before{transform:translate(-50%,-50%) rotate(263deg);transition:all 4s}
.planner-search-shell:focus-within .planner-search-border::before,.planner-search-shell:hover .planner-search-border::before{transform:translate(-50%,-50%) rotate(250deg);transition:all 4s}
.planner-search-main{position:relative;width:min(100%,314px);font-family:"Courier New",monospace}
.planner-search-input{background:#f2e2c4;color:#3a2e20;border:0;width:100%;height:56px;border-radius:10px;padding:0 59px;font-size:18px}
.planner-search-input::placeholder{color:#857754}.planner-search-input:focus{outline:none}
.planner-search-pink{pointer-events:none;position:absolute;width:30px;height:20px;top:10px;left:5px;background:#f28e8e;filter:blur(20px);opacity:.8;transition:all 2s}
.planner-search-main:hover .planner-search-pink{opacity:0}
.planner-search-icon{position:absolute;left:20px;top:15px;color:#c98f65;pointer-events:none}
.planner-search-filter{position:absolute;top:8px;right:8px;width:38px;height:40px;display:grid;place-items:center;overflow:hidden;border-radius:10px;background:linear-gradient(180deg,#a57d52,#846846,#6b5342);z-index:2}
.planner-search-filter-border{position:absolute;top:7px;right:7px;width:40px;height:42px;overflow:hidden;border-radius:10px}
.planner-search-filter-border::before{content:"";position:absolute;top:50%;left:50%;width:600px;height:600px;transform:translate(-50%,-50%) rotate(90deg);background-image:conic-gradient(transparent,#a57d52,transparent 50%,transparent 50%,#a57d52,transparent);animation:planner-search-rotate 4s linear infinite}
@keyframes planner-search-rotate{to{transform:translate(-50%,-50%) rotate(450deg)}}
.planner-search-filter svg{width:27px;height:27px}
.planner-loader-overlay{position:fixed;inset:0;z-index:1000;display:flex;align-items:center;justify-content:center;background:rgba(4,4,10,.78);backdrop-filter:blur(4px)}
[hidden]{display:none!important}
.planner-earth{display:flex;flex-direction:column;align-items:center}
.planner-earth-loader{--watercolor:#3344c1;--landcolor:#7cc133;width:7.5em;height:7.5em;background-color:var(--watercolor);position:relative;overflow:hidden;border-radius:50%;box-shadow:inset 0 .5em rgb(255 255 255 / 25%),inset 0 -.5em rgb(0 0 0 / 25%);border:solid .15em white;animation:planner-earth-startround 1s;animation-iteration-count:1}
.planner-earth p{color:white;display:flex;justify-content:center;align-items:center;padding-top:.25em;font-size:1.25em;font-family:"Gill Sans","Gill Sans MT",Calibri,"Trebuchet MS",sans-serif}
.planner-earth-loader svg:nth-child(1){position:absolute;bottom:-2em;width:7em;height:auto;animation:planner-earth-round1 5s infinite linear .75s}
.planner-earth-loader svg:nth-child(2){position:absolute;top:-3em;width:7em;height:auto;animation:planner-earth-round1 5s infinite linear}
.planner-earth-loader svg:nth-child(3){position:absolute;top:-2.5em;width:7em;height:auto;animation:planner-earth-round2 5s infinite linear}
.planner-earth-loader svg:nth-child(4){position:absolute;bottom:-2.2em;width:7em;height:auto;animation:planner-earth-round2 5s infinite linear .75s}
@keyframes planner-earth-startround{0%,75%{filter:brightness(500%);box-shadow:none}100%{filter:brightness(100%);box-shadow:inset 0 .5em rgb(255 255 255 / 25%),inset 0 -.5em rgb(0 0 0 / 25%)}}
@keyframes planner-earth-round1{0%{left:-2em;opacity:1;transform:skewX(0) rotate(0)}30%{left:-6em;opacity:1;transform:skewX(-25deg) rotate(25deg)}31%{left:-6em;opacity:0;transform:skewX(-25deg) rotate(25deg)}35%{left:7em;opacity:0;transform:skewX(25deg) rotate(-25deg)}45%{left:7em;opacity:1;transform:skewX(25deg) rotate(-25deg)}100%{left:-2em;opacity:1;transform:skewX(0) rotate(0)}}
@keyframes planner-earth-round2{0%{left:5em;opacity:1;transform:skewX(0) rotate(0)}75%{left:-7em;opacity:1;transform:skewX(-25deg) rotate(25deg)}76%{left:-7em;opacity:0;transform:skewX(-25deg) rotate(25deg)}77%{left:8em;opacity:0;transform:skewX(25deg) rotate(-25deg)}80%{left:8em;opacity:1;transform:skewX(25deg) rotate(-25deg)}100%{left:5em;opacity:1;transform:skewX(0) rotate(0)}}
@media(max-width:850px){main{grid-template-columns:1fr}#graph{height:400px}}
</style>
</head>
<body>
<div class="planner-radar-pattern" aria-hidden="true"><div class="planner-radar-center"></div></div>
<div id="planner-loader" class="planner-loader-overlay" role="status" aria-live="polite" hidden>
  <div class="planner-earth">
    <div class="planner-earth-loader">
      <svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 200 200"><path transform="translate(100 100)" d="M29.4,-17.4C33.1,1.8,27.6,16.1,11.5,31.6C-4.7,47,-31.5,63.6,-43,56C-54.5,48.4,-50.7,16.6,-41,-10.9C-31.3,-38.4,-15.6,-61.5,-1.4,-61C12.8,-60.5,25.7,-36.5,29.4,-17.4Z" fill="#7CC133"></path></svg>
      <svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 200 200"><path transform="translate(100 100)" d="M31.7,-55.8C40.3,-50,45.9,-39.9,49.7,-29.8C53.5,-19.8,55.5,-9.9,53.1,-1.4C50.6,7.1,43.6,14.1,41.8,27.6C40.1,41.1,43.4,61.1,37.3,67C31.2,72.9,15.6,64.8,1.5,62.2C-12.5,59.5,-25,62.3,-31.8,56.7C-38.5,51.1,-39.4,37.2,-49.3,26.3C-59.1,15.5,-78,7.7,-77.6,0.2C-77.2,-7.2,-57.4,-14.5,-49.3,-28.4C-41.2,-42.4,-44.7,-63,-38.5,-70.1C-32.2,-77.2,-16.1,-70.8,-2.3,-66.9C11.6,-63,23.1,-61.5,31.7,-55.8Z" fill="#7CC133"></path></svg>
      <svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 200 200"><path transform="translate(100 100)" d="M30.6,-49.2C42.5,-46.1,57.1,-43.7,67.6,-35.7C78.1,-27.6,84.6,-13.8,80.3,-2.4C76.1,8.9,61.2,17.8,52.5,29.1C43.8,40.3,41.4,53.9,33.7,64C26,74.1,13,80.6,2.2,76.9C-8.6,73.1,-17.3,59,-30.6,52.1C-43.9,45.3,-61.9,45.7,-74.1,38.2C-86.4,30.7,-92.9,15.4,-88.6,2.5C-84.4,-10.5,-69.4,-20.9,-60.7,-34.6C-52.1,-48.3,-49.8,-65.3,-40.7,-70C-31.6,-74.8,-15.8,-67.4,-3.2,-61.8C9.3,-56.1,18.6,-52.3,30.6,-49.2Z" fill="#7CC133"></path></svg>
      <svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 200 200"><path transform="translate(100 100)" d="M39.4,-66C48.6,-62.9,51.9,-47.4,52.9,-34.3C53.8,-21.3,52.4,-10.6,54.4,1.1C56.3,12.9,61.7,25.8,57.5,33.2C53.2,40.5,39.3,42.3,28.2,46C17,49.6,8.5,55.1,1.3,52.8C-5.9,50.5,-11.7,40.5,-23.6,37.2C-35.4,34,-53.3,37.5,-62,32.4C-70.7,27.4,-70.4,13.7,-72.4,-1.1C-74.3,-15.9,-78.6,-31.9,-73.3,-43C-68.1,-54.2,-53.3,-60.5,-39.5,-60.9C-25.7,-61.4,-12.9,-56,1.1,-58C15.1,-59.9,30.2,-69.2,39.4,-66Z" fill="#7CC133"></path></svg>
    </div>
    <p>Connecting...</p>
  </div>
</div>
<header><h1>Network Cable / Road Planner</h1><span>Prim and Kruskal · local browser interface · <span id="databaseStatus">Connecting to PostgreSQL…</span></span>
""" + SITE_NAV + r"""</header>
<main>
<section>
  <h2>Network graph</h2>
  <svg id="graph" viewBox="0 0 800 520" role="img" aria-label="Network graph"></svg>
  <fieldset>
    <label>Node <input class="planner-value-input" id="nodeName" maxlength="40" placeholder="Location"></label>
    <label>X <input class="planner-value-input" id="nodeX" type="number" value="100"></label>
    <label>Y <input class="planner-value-input" id="nodeY" type="number" value="100"></label>
    <button onclick="addNode()">Add node</button>
    <button onclick="removeNode()">Delete node</button>
  </fieldset>
  <fieldset>
    <label>From <select id="from"></select></label>
    <label>To <select id="to"></select></label>
    <label>Weight <input class="planner-value-input" id="weight" type="number" min="0.000001" step="any" value="1"></label>
    <label>Penalty × <input class="planner-value-input" id="penalty" type="number" min="1" step="any" value="1"></label>
    <label><input id="edgeBlocked" type="checkbox"> Forbidden</label>
    <button onclick="addEdge()">Add edge</button>
    <button onclick="removeEdge()">Delete edge</button>
  </fieldset>
  <fieldset>
    <label>Prim start <select id="start"></select></label>
    <label>Domain <select id="domain"><option value="cable">Cable Planning (m)</option><option value="road">Road Planning (km)</option></select></label>
    <label>Rate Rs/unit <input class="planner-value-input" id="costPerUnit" type="number" min="0" step="any" value="100"></label>
    <label>Fixed Rs <input class="planner-value-input" id="fixedCost" type="number" min="0" step="any" value="500"></label>
    <button onclick="run('kruskal')">Run Kruskal</button>
    <button onclick="run('prim')">Run Prim</button>
    <button onclick="compare()">Compare both</button>
    <button onclick="loadSample()">Load CLRS sample</button>
  </fieldset>
  <fieldset>
    <label>Random nodes <input class="planner-value-input" id="randomCount" type="number" min="1" max="500" value="12"></label>
    <label>Density <input class="planner-value-input" id="randomDensity" type="number" min="0" max="1" step="0.05" value="0.3"></label>
    <label><input id="ensureConnected" type="checkbox" checked> Ensure connected</label>
    <button onclick="randomGraph()">Generate random graph</button>
  </fieldset>
  <fieldset>
    <input id="graphFile" type="file" accept=".json,.csv,application/json,text/csv">
    <button onclick="importGraph()">Import selected file</button>
    <button onclick="exportGraph('json')">Export JSON</button>
    <button onclick="exportGraph('csv')">Export CSV</button>
    <button onclick="loadHistory()">Refresh history</button>
    <button onclick="runBenchmark()">Benchmark</button>
  </fieldset>
  <p id="status" class="muted">Ready.</p>
</section>
<section>
  <h2>Minimum network</h2>
  <div class="planner-search-shell">
    <div class="planner-search-grid" aria-hidden="true"></div>
    <div class="planner-search-layer planner-search-glow"></div>
    <div class="planner-search-layer planner-search-dark"></div>
    <div class="planner-search-layer planner-search-dark"></div>
    <div class="planner-search-layer planner-search-dark"></div>
    <div class="planner-search-layer planner-search-white"></div>
    <div class="planner-search-layer planner-search-border"></div>
    <div id="planner-search-main" class="planner-search-main">
      <input class="planner-search-input" id="graphSearch" type="search" placeholder="Search nodes or edges..." aria-label="Search nodes or edges">
      <div class="planner-search-pink"></div>
      <div class="planner-search-filter-border"></div>
      <div class="planner-search-filter" aria-hidden="true"><svg fill="none" viewBox="4.8 4.56 14.832 15.408" preserveAspectRatio="none"><path stroke-linejoin="round" stroke-linecap="round" stroke-miterlimit="10" stroke-width="1" stroke="#d6d6e6" d="M8.16 6.65002H15.83C16.47 6.65002 16.99 7.17002 16.99 7.81002V9.09002C16.99 9.56002 16.7 10.14 16.41 10.43L13.91 12.64C13.56 12.93 13.33 13.51 13.33 13.98V16.48C13.33 16.83 13.1 17.29 12.81 17.47L12 17.98C11.24 18.45 10.2 17.92 10.2 16.99V13.91C10.2 13.5 9.97 12.98 9.73 12.69L7.52 10.36C7.23 10.08 7 9.55002 7 9.20002V7.87002C7 7.17002 7.52 6.65002 8.16 6.65002Z"></path></svg></div>
      <div class="planner-search-icon" aria-hidden="true"><svg width="24" height="24" fill="none" stroke="#c98f65" stroke-width="2" viewBox="0 0 24 24"><circle cx="11" cy="11" r="8"></circle><path d="m21 21-4.35-4.35"></path></svg></div>
    </div>
  </div>
  <p id="summary">Add locations and connections, then run an algorithm.</p>
  <table><thead><tr><th>Selected connection</th><th>Cost</th></tr></thead><tbody id="result"></tbody></table>
  <h2 style="margin-top:18px">Algorithm step log</h2><pre id="steps"></pre>
  <h2 style="margin-top:18px">Recent database runs</h2>
  <table><thead><tr><th>Time / algorithm</th><th>Cost</th><th>Nodes / edges</th></tr></thead><tbody id="history"></tbody></table>
  <h2 style="margin-top:18px">Benchmark results</h2><pre id="benchmarkResults">No benchmark run yet.</pre>
  <p class="muted">Your network changes and algorithm runs are saved automatically to your workspace.</p>
</section>
</main>
<script>
const svg=document.getElementById('graph');
const esc=s=>String(s).replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const loader=document.getElementById('planner-loader');
const loaderTokens=new Set();
let activeClickToken=null;
let latestResult=null;
function updateLoader(){loader.hidden=loaderTokens.size===0}
document.addEventListener('click',event=>{
  if(!event.target.closest('button'))return;
  const token={inFlight:0,minElapsed:false,finished:false};
  loaderTokens.add(token);activeClickToken=token;updateLoader();
  setTimeout(()=>{if(token.inFlight===0)token.finished=true;releaseLoaderIfReady(token)},0);
  setTimeout(()=>{token.minElapsed=true;releaseLoaderIfReady(token)},3000);
},true);
function releaseLoaderIfReady(token){if(token.finished&&token.minElapsed){loaderTokens.delete(token);updateLoader()}}
async function api(url,body){
  const token=activeClickToken;activeClickToken=null;if(token)token.inFlight++;
  try{
    const response=await fetch(url,{method:body?'POST':'GET',headers:{'Content-Type':'application/json'},body:body?JSON.stringify(body):undefined});
    const type=response.headers.get('content-type')||'';
    const data=type.includes('json')?await response.json():await response.text();
    if(!response.ok)throw Error(typeof data==='object'?(data.error||response.statusText):data||response.statusText);return data;
  }finally{if(token){token.inFlight--;token.finished=true;releaseLoaderIfReady(token)}}
}
function say(text,error=false){const el=document.getElementById('status');el.textContent=text;el.className=error?'error':'muted'}
function invalidateRun(){
  latestResult=null;
  document.getElementById('summary').textContent='Add locations and connections, then run an algorithm.';
  document.getElementById('result').innerHTML='';
  document.getElementById('steps').textContent='';
}
function runOptions(){return{domain:document.getElementById('domain').value,cost_per_unit:Number(document.getElementById('costPerUnit').value),fixed_cost:Number(document.getElementById('fixedCost').value)}}
function renderRunDetails(){
  if(!latestResult)return;
  const query=document.getElementById('graphSearch').value.trim().toLowerCase();
  const edgeMatches=e=>!query||`${e.source} ${e.target} ${e.weight}`.toLowerCase().includes(query);
  document.getElementById('result').innerHTML=latestResult.mst_edges.filter(edgeMatches).map(e=>`<tr><td>${esc(e.source)} — ${esc(e.target)}</td><td>${e.weight}</td></tr>`).join('');
  document.getElementById('steps').textContent=latestResult.steps.filter(s=>edgeMatches(s.edge)).map(s=>`${s.action.toUpperCase()}: ${s.edge.source} — ${s.edge.target} (${s.edge.weight}) — ${s.reason}`).join('\n');
}
async function refresh(){
  const g=await api('/api/graph');const names=g.nodes.map(n=>n.name);
  for(const id of ['from','to','start']){
    const sel=document.getElementById(id),old=sel.value;sel.innerHTML=names.map(n=>`<option>${esc(n)}</option>`).join('');
    if(names.includes(old))sel.value=old;
  }
  svg.innerHTML='';
  const query=document.getElementById('graphSearch').value.trim().toLowerCase();
  const selected=new Set((latestResult?.mst_edges||[]).map(e=>[e.source,e.target].sort().join('|')));
  const maxX=Math.max(1,...g.nodes.map(n=>n.x)),minX=Math.min(0,...g.nodes.map(n=>n.x));
  const maxY=Math.max(1,...g.nodes.map(n=>n.y)),minY=Math.min(0,...g.nodes.map(n=>n.y));
  const px=x=>35+(x-minX)/(maxX-minX||1)*730,py=y=>485-(y-minY)/(maxY-minY||1)*450;
  for(const e of g.edges){
    if(query&&!`${e.source} ${e.target} ${e.weight}`.toLowerCase().includes(query))continue;
    const a=g.nodes.find(n=>n.name===e.source),b=g.nodes.find(n=>n.name===e.target);
    if(!a||!b)continue;
    const line=document.createElementNS('http://www.w3.org/2000/svg','line');
    line.setAttribute('x1',px(a.x));line.setAttribute('y1',py(a.y));line.setAttribute('x2',px(b.x));line.setAttribute('y2',py(b.y));
    const chosen=selected.has([e.source,e.target].sort().join('|'));
    line.setAttribute('stroke',chosen?'#a78bfa':'#9aaab2');line.setAttribute('stroke-width',chosen?5:2);svg.appendChild(line);
    const label=document.createElementNS('http://www.w3.org/2000/svg','text');
    label.setAttribute('x',(px(a.x)+px(b.x))/2);label.setAttribute('y',(py(a.y)+py(b.y))/2-5);label.setAttribute('font-size','12');label.textContent=e.weight;svg.appendChild(label);
  }
  for(const n of g.nodes){
    if(query&&!n.name.toLowerCase().includes(query))continue;
    const circle=document.createElementNS('http://www.w3.org/2000/svg','circle');circle.setAttribute('cx',px(n.x));circle.setAttribute('cy',py(n.y));circle.setAttribute('r',18);circle.setAttribute('class','node');svg.appendChild(circle);
    const label=document.createElementNS('http://www.w3.org/2000/svg','text');label.setAttribute('x',px(n.x));label.setAttribute('y',py(n.y)+4);label.setAttribute('fill','white');label.setAttribute('text-anchor','middle');label.setAttribute('font-size','11');label.textContent=n.name;svg.appendChild(label);
  }
}
async function addNode(){try{await api('/api/node',{name:document.getElementById('nodeName').value,x:Number(document.getElementById('nodeX').value),y:Number(document.getElementById('nodeY').value)});invalidateRun();await refresh();say('Location added.')}catch(e){say(e.message,true)}}
async function removeNode(){try{await api('/api/remove-node',{name:document.getElementById('nodeName').value});invalidateRun();await refresh();say('Location deleted.')}catch(e){say(e.message,true)}}
async function addEdge(){try{await api('/api/edge',{source:document.getElementById('from').value,target:document.getElementById('to').value,weight:Number(document.getElementById('weight').value),blocked:document.getElementById('edgeBlocked').checked,penalty_multiplier:Number(document.getElementById('penalty').value)});invalidateRun();await refresh();say('Connection saved to PostgreSQL.')}catch(e){say(e.message,true)}}
async function removeEdge(){try{await api('/api/remove-edge',{source:document.getElementById('from').value,target:document.getElementById('to').value});invalidateRun();await refresh();say('Connection deleted.')}catch(e){say(e.message,true)}}
async function loadSample(){try{await api('/api/sample',{});invalidateRun();await refresh();say('Loaded CLRS example into PostgreSQL.')}catch(e){say(e.message,true)}}
async function run(algorithm){try{
  const r=await api('/api/run',{algorithm,start:document.getElementById('start').value,...runOptions()});
  latestResult=r;
  document.getElementById('summary').textContent=`${algorithm}: network cost ${r.total_cost}; ${r.mst_edges.length} selected edges; ${r.component_count} component(s); ${r.runtime_seconds.toFixed(6)} s. ${r.domain_cost.unit} × rate + fixed = Rs ${r.domain_cost.total}; full-mesh savings Rs ${r.full_mesh_savings.toFixed(2)}${r.is_disconnected?' — disconnected graph, minimum spanning forest':''}`;
  renderRunDetails();
  await Promise.all([refresh(),loadHistory()]);say(`${algorithm} complete; run #${r.run_id} persisted.`);
}catch(e){say(e.message,true)}}
async function compare(){try{
  const response=await api('/api/compare',{start:document.getElementById('start').value,...runOptions()});
  latestResult=response.Kruskal;
  document.getElementById('summary').textContent=`Comparison: Kruskal Rs ${response.Kruskal.domain_cost.total}, ${response.Kruskal.runtime_seconds.toFixed(6)}s; Prim Rs ${response.Prim.domain_cost.total}, ${response.Prim.runtime_seconds.toFixed(6)}s; costs ${response.costs_match?'match':'differ'}. Both runs are in PostgreSQL history.`;
  renderRunDetails();await Promise.all([refresh(),loadHistory()]);say('Algorithm comparison complete.');
}catch(e){say(e.message,true)}}
async function randomGraph(){try{
  const r=await api('/api/random',{node_count:Number(document.getElementById('randomCount').value),density:Number(document.getElementById('randomDensity').value),ensure_connected:document.getElementById('ensureConnected').checked,weight_min:1,weight_max:100});
  invalidateRun();await refresh();say(`Generated ${r.node_count} nodes and saved graph to PostgreSQL.`);
}catch(e){say(e.message,true)}}
function downloadFile(name,content,type){
  const link=document.createElement('a');link.href=URL.createObjectURL(new Blob([content],{type}));link.download=name;link.click();URL.revokeObjectURL(link.href);
}
async function exportGraph(format){try{
  const data=await api(format==='json'?'/api/graph':'/api/export/csv');
  downloadFile(`network-graph.${format}`,format==='json'?JSON.stringify(data,null,2):data,format==='json'?'application/json':'text/csv');
  say(`Graph exported as ${format.toUpperCase()}.`);
}catch(e){say(e.message,true)}}
async function importGraph(){try{
  const file=document.getElementById('graphFile').files[0];if(!file)throw Error('Choose a JSON or CSV file first.');
  const text=await file.text();
  if(file.name.toLowerCase().endsWith('.csv'))await api('/api/graph/import-csv',{csv:text});
  else await api('/api/graph/import',{graph:JSON.parse(text)});
  invalidateRun();await refresh();say(`Imported ${file.name} into PostgreSQL.`);
}catch(e){say(e.message,true)}}
async function loadHistory(){try{
  const rows=await api('/api/history?limit=10');
  document.getElementById('history').innerHTML=rows.map(r=>`<tr><td>${esc(new Date(r.created_at).toLocaleString())}<br>${esc(r.algorithm)} #${r.id}</td><td>${Number(r.total_cost).toFixed(2)}</td><td>${r.node_count} / ${r.edge_count}</td></tr>`).join('');
}catch(e){say(e.message,true)}}
async function runBenchmark(){try{
  const rows=await api('/api/benchmark',{node_counts:[10,25,50,100],repeats:1});
  document.getElementById('benchmarkResults').textContent=rows.map(r=>`${r.node_count} nodes | Prim ${r.prim_seconds.toFixed(6)} s | Kruskal ${r.kruskal_seconds.toFixed(6)} s`).join('\n');
  say('Benchmark complete.');
}catch(e){say(e.message,true)}}
document.getElementById('graphSearch').addEventListener('input',()=>{
  renderRunDetails();
  refresh().catch(e=>say(e.message,true));
});
api('/api/health').then(()=>{document.getElementById('databaseStatus').textContent='PostgreSQL connected';loadHistory()}).catch(e=>{document.getElementById('databaseStatus').textContent='PostgreSQL unavailable';say(e.message,true)});
refresh().catch(e=>say(e.message,true));
</script>
</body>
</html>"""


class PlannerHandler(BaseHTTPRequestHandler):
    """HTTP API and multi-page browser interface."""

    store: PostgresStore | None = None

    def handle_one_request(self) -> None:
        self._request_started_at = perf_counter()
        super().handle_one_request()

    def log_message(self, format_string: str, *args: Any) -> None:
        print(f"[planner] {self.address_string()} {format_string % args}")

    def _send(
        self,
        status: int,
        payload: object,
        content_type: str = "application/json",
        headers: dict[str, str] | None = None,
    ) -> None:
        if content_type == "application/json":
            content = json.dumps(payload).encode("utf-8")
        else:
            content = str(payload).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", f"{content_type}; charset=utf-8")
        self.send_header("Content-Length", str(len(content)))
        self.send_header("X-Content-Type-Options", "nosniff")
        for name, value in (headers or {}).items():
            self.send_header(name, value)
        self.end_headers()
        self.wfile.write(content)
        METRICS.observe_request(
            self.command,
            urlparse(self.path).path,
            status,
            perf_counter() - self._request_started_at,
        )

    def _session_email(self) -> str | None:
        cookie = SimpleCookie()
        try:
            cookie.load(self.headers.get("Cookie", ""))
        except CookieError:
            return None
        morsel = cookie.get("planner_session")
        token = morsel.value if morsel is not None else None
        return LOGIN_SESSIONS.get_email(token)

    def _redirect(self, location: str) -> None:
        self._send(302, "", "text/plain", headers={"Location": location})

    def _body(self) -> dict[str, Any]:
        try:
            size = int(self.headers.get("Content-Length", "0"))
            if size > 10_000_000:
                raise ValueError("Request body is too large.")
            value = json.loads(self.rfile.read(size) or b"{}")
        except (json.JSONDecodeError, UnicodeDecodeError) as error:
            raise ValueError("Request body must be valid JSON.") from error
        if not isinstance(value, dict):
            raise ValueError("Request body must be a JSON object.")
        return value

    def _store(self) -> PostgresStore:
        store = type(self).store
        if store is None:
            raise RuntimeError("PostgreSQL is not configured.")
        return store

    @staticmethod
    def _load_graph(store: PostgresStore) -> Graph:
        graph = store.load_graph()
        METRICS.set_graph_size(graph.node_count, graph.edge_count)
        return graph

    @staticmethod
    def _save_graph(store: PostgresStore, graph: Graph) -> None:
        store.save_graph(graph)
        METRICS.set_graph_size(graph.node_count, graph.edge_count)

    def _database_error(self, error: Exception) -> None:
        METRICS.set_database_up(False)
        print(f"[planner] Database request failed: {error}", file=sys.stderr)
        self._send(
            503,
            {
                "error": (
                    "PostgreSQL is unavailable. Start the database with "
                    "`docker compose up -d db` and retry."
                )
            },
        )

    @staticmethod
    def _result_payload(
        algorithm: str,
        graph: Graph,
        result: Any,
        store: PostgresStore,
        start_node: str | None,
        domain: str,
        cost_per_unit: float,
        fixed_cost: float,
    ) -> dict[str, object]:
        domain_cost = calculate_domain_cost(
            result.total_cost,
            domain,
            cost_per_unit,
            fixed_cost,
        )
        savings, savings_percent = savings_report(graph, result.total_cost)
        run_id = store.record_run(algorithm, graph, result, start_node)
        METRICS.record_algorithm(algorithm)
        return {
            "run_id": run_id,
            "algorithm": algorithm,
            "mst_edges": [
                {
                    "source": edge.source,
                    "target": edge.target,
                    "weight": edge.effective_weight,
                }
                for edge in result.mst_edges
            ],
            "total_cost": result.total_cost,
            "component_count": result.component_count,
            "is_disconnected": result.is_disconnected,
            "runtime_seconds": result.stats.runtime_seconds,
            "stats": asdict(result.stats),
            "domain_cost": asdict(domain_cost),
            "full_mesh_savings": savings,
            "full_mesh_savings_percent": savings_percent,
            "steps": [step.as_dict() for step in result.steps],
        }

    def do_GET(self) -> None:
        parsed = urlparse(self.path)
        try:
            path = parsed.path
            email = self._session_email()
            if path == "/metrics":
                self._send(200, METRICS.render(), "text/plain; version=0.0.4")
            elif path == "/api/health":
                self._store().ping()
                METRICS.set_database_up(True)
                self._send(200, {"database": "connected"})
            elif path in {"/", "/login"}:
                if email is not None:
                    self._redirect("/dashboard")
                else:
                    self._send(200, LOGIN_PAGE, "text/html")
            elif path == "/api/session":
                if email is None:
                    self._send(401, {"error": "Sign in to access your workspace."})
                else:
                    self._send(200, {"authenticated": True, "email": email})
            elif path in STATIC_PAGES or path == "/planner":
                if email is None:
                    self._redirect("/login")
                elif path == "/planner":
                    self._send(200, PAGE, "text/html")
                else:
                    self._send(200, STATIC_PAGES[path], "text/html")
            elif path == "/api/graph" and email is not None:
                self._send(200, graph_to_dict(self._load_graph(self._store())))
            elif path == "/api/export/csv" and email is not None:
                self._send(
                    200,
                    graph_to_csv(self._load_graph(self._store())),
                    "text/csv",
                )
            elif path == "/api/history" and email is not None:
                values = parse_qs(parsed.query).get("limit", ["20"])
                self._send(200, self._store().recent_runs(int(values[0])))
            elif path in {"/api/graph", "/api/export/csv", "/api/history"}:
                self._send(401, {"error": "Sign in to access your workspace."})
            else:
                self._send(404, {"error": "Not found."})
        except (ValueError, TypeError) as error:
            self._send(400, {"error": str(error)})
        except (psycopg.Error, RuntimeError) as error:
            self._database_error(error)

    def do_POST(self) -> None:
        path = urlparse(self.path).path
        try:
            if path == "/api/login":
                body = self._body()
                supplied_email = body.get("email")
                supplied_password = body.get("password")
                email = supplied_email.strip().casefold() if isinstance(supplied_email, str) else ""
                password = supplied_password if isinstance(supplied_password, str) else ""
                email_matches = hmac.compare_digest(
                    email, DEMO_LOGIN_EMAIL.strip().casefold()
                )
                password_matches = hmac.compare_digest(
                    password, DEMO_LOGIN_PASSWORD
                )
                if not email_matches or not password_matches:
                    self._send(401, {"error": "Email or password is incorrect."})
                    return
                token = LOGIN_SESSIONS.create(DEMO_LOGIN_EMAIL)
                self._send(
                    200,
                    {"authenticated": True, "email": DEMO_LOGIN_EMAIL},
                    headers={
                        "Set-Cookie": (
                            f"planner_session={token}; Path=/; HttpOnly; "
                            f"SameSite=Lax; Max-Age={SESSION_TTL_SECONDS}"
                        )
                    },
                )
                return
            if path == "/api/logout":
                cookie = SimpleCookie()
                try:
                    cookie.load(self.headers.get("Cookie", ""))
                except CookieError:
                    pass
                morsel = cookie.get("planner_session")
                LOGIN_SESSIONS.revoke(morsel.value if morsel is not None else None)
                self._send(
                    200,
                    {"authenticated": False},
                    headers={
                        "Set-Cookie": (
                            "planner_session=; Path=/; HttpOnly; SameSite=Lax; "
                            "Max-Age=0"
                        )
                    },
                )
                return
            if self._session_email() is None:
                self._send(401, {"error": "Sign in to access your workspace."})
                return
            body = self._body()
            store = self._store()
            if path == "/api/node":
                graph = self._load_graph(store)
                graph.add_node(
                    Node(
                        str(body["name"]),
                        float(body.get("x", 0)),
                        float(body.get("y", 0)),
                    )
                )
                self._save_graph(store, graph)
                self._send(201, {"ok": True})
            elif path == "/api/edge":
                graph = self._load_graph(store)
                edge = graph.add_edge(
                    str(body["source"]),
                    str(body["target"]),
                    float(body["weight"]),
                    bool(body.get("blocked", False)),
                    float(body.get("penalty_multiplier", 1)),
                )
                self._save_graph(store, graph)
                self._send(
                    201,
                    {"ok": True, "weight": edge.effective_weight},
                )
            elif path == "/api/remove-node":
                graph = self._load_graph(store)
                graph.remove_node(str(body["name"]))
                self._save_graph(store, graph)
                self._send(200, {"ok": True})
            elif path == "/api/remove-edge":
                graph = self._load_graph(store)
                graph.remove_edge(str(body["source"]), str(body["target"]))
                self._save_graph(store, graph)
                self._send(200, {"ok": True})
            elif path == "/api/sample":
                sample = Path(__file__).parent / "data" / "samples" / "clrs.json"
                self._save_graph(store, load_json(sample))
                self._send(200, {"ok": True})
            elif path == "/api/graph/import":
                graph = graph_from_dict(body.get("graph"))
                self._save_graph(store, graph)
                self._send(200, {"ok": True})
            elif path == "/api/graph/import-csv":
                csv_content = body.get("csv")
                if not isinstance(csv_content, str):
                    raise ValueError("CSV import must provide text content.")
                self._save_graph(store, graph_from_csv(csv_content))
                self._send(200, {"ok": True})
            elif path == "/api/random":
                node_count = int(body.get("node_count", 10))
                if not 1 <= node_count <= 500:
                    raise ValueError("Random graph size must be from 1 to 500 nodes.")
                graph = generate_random_graph(
                    node_count=node_count,
                    density=float(body.get("density", 0.3)),
                    weight_range=(
                        float(body.get("weight_min", 1)),
                        float(body.get("weight_max", 100)),
                    ),
                    ensure_connected=bool(body.get("ensure_connected", True)),
                    seed=body.get("seed"),
                )
                self._save_graph(store, graph)
                self._send(200, {"ok": True, "node_count": graph.node_count})
            elif path == "/api/run":
                graph = self._load_graph(store)
                algorithm = str(body.get("algorithm", "")).lower()
                if algorithm == "kruskal":
                    result = Kruskal().run(graph)
                    display_algorithm = "Kruskal"
                elif algorithm == "prim":
                    result = Prim().run(graph, body.get("start") or None)
                    display_algorithm = "Prim"
                else:
                    self._send(400, {"error": "Algorithm must be Prim or Kruskal."})
                    return
                self._send(
                    200,
                    self._result_payload(
                        display_algorithm,
                        graph,
                        result,
                        store,
                        body.get("start") or None,
                        str(body.get("domain", "cable")),
                        float(body.get("cost_per_unit", 100)),
                        float(body.get("fixed_cost", 0)),
                    ),
                )
            elif path == "/api/compare":
                graph = self._load_graph(store)
                start = body.get("start") or None
                domain = str(body.get("domain", "cable"))
                rate = float(body.get("cost_per_unit", 100))
                fixed_cost = float(body.get("fixed_cost", 0))
                results = {
                    "Kruskal": Kruskal().run(graph),
                    "Prim": Prim().run(graph, start),
                }
                response = {
                    name: self._result_payload(
                        name, graph, result, store, start, domain, rate, fixed_cost
                    )
                    for name, result in results.items()
                }
                response["costs_match"] = abs(
                    results["Kruskal"].total_cost - results["Prim"].total_cost
                ) < 1e-9
                self._send(200, response)
            elif path == "/api/benchmark":
                counts = body.get("node_counts", [10, 25, 50])
                if (
                    not isinstance(counts, list)
                    or not counts
                    or any(not isinstance(value, int) or not 1 <= value <= 500 for value in counts)
                ):
                    raise ValueError("Benchmark node counts must be between 1 and 500.")
                rows = benchmark_node_counts(counts, int(body.get("repeats", 1)))
                self._send(200, [asdict(row) for row in rows])
            else:
                self._send(404, {"error": "Not found."})
        except (KeyError, TypeError, ValueError) as error:
            self._send(400, {"error": str(error)})
        except (psycopg.Error, RuntimeError) as error:
            self._database_error(error)


def main() -> None:
    """Initialize PostgreSQL then serve the browser UI on loopback only."""
    store = PostgresStore(os.getenv("DATABASE_URL", DEFAULT_DATABASE_URL))
    try:
        store.initialize()
        sample = Path(__file__).parent / "data" / "samples" / "clrs.json"
        store.seed_graph_if_uninitialized(load_json(sample))
        METRICS.set_database_up(True)
        graph = store.load_graph()
        METRICS.set_graph_size(graph.node_count, graph.edge_count)
    except psycopg.Error as error:
        print(
            "PostgreSQL is unavailable. Start it with `docker compose up -d db` "
            f"and retry. Details: {error}",
            file=sys.stderr,
        )
        raise SystemExit(1) from error
    PlannerHandler.store = store
    server = ThreadingHTTPServer((HOST, PORT), PlannerHandler)
    print(f"Network Cable / Road Planner available at http://{HOST}:{PORT}")
    print(f"Prometheus metrics available at http://{HOST}:{PORT}/metrics")
    print("Press Ctrl+C to stop.")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopping local planner.")
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
