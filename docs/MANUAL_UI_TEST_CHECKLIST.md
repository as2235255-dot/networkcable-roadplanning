# Manual UI Test Checklist

## Startup
- [ ] `python main.py` opens the window without a traceback.
- [ ] `python main.py --console` prints two CLRS results with cost 37.
- [ ] A missing Tk display produces a clear error instead of a traceback.

## Nodes
- [ ] Clicking the canvas with a name creates a node.
- [ ] Duplicate and blank names show clear errors.
- [ ] Deleting a node removes all incident edges.

## Edges
- [ ] Euclidean mode calculates a positive distance weight.
- [ ] Manual mode accepts a positive weight.
- [ ] Zero, negative, and non-numeric weights show clear errors.
- [ ] Self-loops are rejected.
- [ ] Parallel edges retain only the cheapest edge.
- [ ] Forbidden edges are excluded from both MST algorithms.

## Algorithms
- [ ] Prim and Kruskal both produce CLRS cost 37.
- [ ] The selected-edge table contains eight edges for the CLRS graph.
- [ ] A disconnected graph returns a spanning forest and warning.
- [ ] Empty graph and single-node graph do not crash.
- [ ] Side-by-side costs agree.

## Animation
- [ ] Next advances one step.
- [ ] Previous returns one step.
- [ ] Play advances automatically.
- [ ] Pause stops Play.
- [ ] Speed slider changes the delay.

## Browser and PostgreSQL
- [ ] `docker compose up --build -d` starts healthy PostgreSQL, web app, and Prometheus services.
- [ ] A signed-out visitor is sent to the login entrance before viewing planner pages or data APIs.
- [ ] The configured demo account can sign in; invalid credentials are rejected.
- [ ] Signing in opens the personalized workspace; signing out revokes access.
- [ ] Home, Planner, Dashboard, Run History, About, API Reference, and Monitoring pages load.
- [ ] Dashboard shows the PostgreSQL status and active graph counts.
- [ ] Run History displays runs persisted by the planner.
- [ ] `/metrics` returns Prometheus text-format request, algorithm, graph, and database metrics.
- [ ] Prometheus at `http://127.0.0.1:9090` reports the `network-planner` target as UP.
- [ ] `docker compose up -d db` starts a healthy PostgreSQL container on loopback.
- [ ] `python web_app.py` shows PostgreSQL as connected.
- [ ] Adding/removing nodes and edges persists after reloading the browser page.
- [ ] JSON and CSV import/export work through the browser controls.
- [ ] Prim/Kruskal comparison writes two entries to recent run history.
- [ ] Refreshing history shows persisted metrics and algorithm.
- [ ] Generating a random graph updates the stored graph.
- [ ] Restarting the planner retains graph and run history.

## Desktop storage and export
- [ ] JSON save/load round-trip is correct.
- [ ] CSV save/load round-trip is correct.
- [ ] A SQLite desktop run row is created after a run.
- [ ] PNG and PDF exports create openable files.

## Performance
- [ ] Random 500-node benchmark completes outside the interactive step animation.
- [ ] The UI remains responsive during benchmark summary work.
