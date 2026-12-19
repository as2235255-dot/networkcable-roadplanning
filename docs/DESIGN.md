# Network Cable / Road Planner — Design Document

## 1. Requirements

### Functional
- Model nodes and weighted, undirected connections.
- Validate nodes, weights, parallel edges, and self-loops.
- Find minimum spanning trees or spanning forests.
- Visualize selected edges and expose step-by-step decisions.
- Compare Prim and Kruskal.
- Import/export graphs and persist runs.
- Generate random graphs and export graph reports.

### Non-functional
- Python 3.10+ and readable beginner-oriented code.
- No global application state.
- Core algorithms are independent of Tkinter.
- Storage and algorithms are separately testable.
- GUI errors are shown through message boxes, not raw tracebacks.

## 2. Architecture

```mermaid
flowchart LR
  U[User] --> UI[Tkinter Presentation]
  U --> WEB[Browser pages]
  WEB --> API[Python HTTP API]
  API --> PG[(PostgreSQL)]
  API --> PROM[Prometheus metrics endpoint]
  PROM --> MON[Prometheus scraper]
  UI --> CTRL[Controller / Validation]
  CTRL --> CORE[Graph / Algorithms / Generator]
  CTRL --> ANALYSIS[Metrics / Benchmark]
  CTRL --> DATA[JSON / CSV / SQLite / PostgreSQL]
  CORE --> NX[NetworkX test oracle only]
  UI --> MPL[Matplotlib Canvas]
```

The core contains no GUI dependencies. Presentation calls typed controller
methods. Storage and analysis are independently importable.

## 3. Class diagram

```mermaid
classDiagram
  class Node {
    +name: str
    +x: float
    +y: float
  }
  class Edge {
    +source: str
    +target: str
    +weight: float
    +blocked: bool
    +penalty_multiplier: float
  }
  class Graph {
    +nodes
    +edges
    +add_node()
    +remove_node()
    +add_edge()
  }
  class UnionFind {
    +find()
    +union()
  }
  class Kruskal
  class Prim
  class AlgorithmResult
  class MainWindow
  class GraphCanvas
  class RunHistory
  Graph "1" *-- "*" Node
  Graph "1" *-- "*" Edge
  Kruskal --> Graph
  Kruskal --> UnionFind
  Prim --> Graph
  MainWindow --> Graph
  MainWindow --> GraphCanvas
  MainWindow --> RunHistory
```

## 4. Data flow

```mermaid
flowchart TD
  A[Node and edge input] --> B[Graph validation]
  B --> C[Select algorithm]
  C --> D[Prim heap or Kruskal sort + Union-Find]
  D --> E[AlgorithmResult: edges, cost, steps, stats]
  E --> F[Highlight canvas and table]
  E --> G[Animation and text log]
  E --> H[PostgreSQL browser run history]
  E --> J[SQLite desktop run history]
  B --> I[JSON / CSV storage]
```

## 5. Kruskal flowchart

```mermaid
flowchart TD
  A[Create UnionFind] --> B[Sort edges by effective weight]
  B --> C{Next edge?}
  C -->|No| F[Return forest and stats]
  C -->|Yes| D{Endpoints in separate sets?}
  D -->|Yes| E[Union and accept edge]
  D -->|No| R[Reject edge: cycle]
  E --> C
  R --> C
```

Cycle property: an edge closing a cycle is never needed for minimum cost.

## 6. Prim flowchart

```mermaid
flowchart TD
  A[Select start; create empty visited set] --> B[Push incident cut edges]
  B --> C{Heap empty?}
  C -->|No| D[Pop lightest edge]
  D --> E{Target already visited?}
  E -->|Yes| R[Reject]
  E -->|No| F[Accept edge and visit target]
  F --> G[Push new frontier edges]
  G --> C
  R --> C
  C -->|Yes| H{Unvisited component?}
  H -->|Yes| I[Start next component]
  H -->|No| J[Return forest]
  I --> B
```

Cut property: the lightest edge crossing a visited/unvisited cut is safe.
