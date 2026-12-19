# 15 Likely Viva Questions

1. **What is an MST?** A spanning tree with minimum total edge weight.
2. **How does Prim work?** It grows one component using the lightest frontier edge.
3. **How does Kruskal work?** It examines sorted edges and rejects cycle-producing edges.
4. **Why is a heap used in Prim?** It efficiently retrieves the minimum edge weight.
5. **Why Union-Find in Kruskal?** It detects whether endpoints are already connected.
6. **What is path compression?** It shortens the parent chain during repeated finds.
7. **What is union by rank?** It attaches a shorter tree beneath a taller one.
8. **Explain the cut property.** A lightest crossing edge belongs to some MST.
9. **Explain the cycle property.** A heaviest edge on a cycle cannot belong to an MST.
10. **What is a spanning forest?** One spanning tree for each component of a disconnected graph.
11. **How are parallel edges handled?** The cheapest edge for that endpoint pair is kept.
12. **Why reject negative weights?** Project costs should be positive and negative values break domain assumptions.
13. **What is the Prim complexity?** O(E log V) with a binary heap.
14. **What is the Kruskal complexity?** O(E log E) sorting plus near-linear Union-Find operations.
15. **Why is NetworkX only in tests?** The algorithms must be implemented independently; NetworkX is a verification oracle.
