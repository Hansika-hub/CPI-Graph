"""Discover and validate classification hierarchies."""
from collections import Counter, defaultdict


def validate(codes, edges):
    """Check parent uniqueness, endpoint membership and the absence of cycles."""
    parents = {}
    for child, parent in edges:
        if child not in codes or parent not in codes:
            raise ValueError(f"Unknown endpoint in {child!r} -> {parent!r}")
        if child in parents and parents[child] != parent:
            raise ValueError(f"Multiple parents for {child!r}")
        parents[child] = parent

    visited = set()
    for start in parents:
        chain = set()
        node = start
        while node in parents and node not in visited:
            if node in chain:
                raise ValueError(f"Cycle involving {node!r}")
            chain.add(node)
            node = parents[node]
        visited.update(chain)
    return sorted(codes - parents.keys())


def prefix_edges(codes, delimiter):
    edges = set()
    for code in codes:
        prefix = code
        while delimiter in prefix:
            prefix = prefix.rsplit(delimiter, 1)[0]
            if prefix in codes:
                edges.add((code, prefix))
                break
    return edges


def root_from_levels(levels, edges, roots):
    """Use a singleton disconnected level above one observed top level."""
    observed = {levels[code] for edge in edges for code in edge}
    counts = Counter(levels.values())
    untouched = counts.keys() - observed
    parent_levels = defaultdict(set)
    for child, parent in edges:
        parent_levels[levels[child]].add(levels[parent])

    if len(untouched) != 1:
        return None
    missing_level, = untouched
    top_levels = observed - parent_levels.keys()
    if counts[missing_level] != 1 or len(top_levels) != 1:
        return None
    top_level, = top_levels
    root, = (code for code, level in levels.items() if level == missing_level)
    if set(roots) - {root} != {code for code in levels if levels[code] == top_level}:
        return None
    return root


def discover(rows):
    """Use only codes and optional level labels. Return proposals and evidence."""
    codes = set()
    levels = {}
    for code, level in rows:
        if not isinstance(code, str) or not code.strip() or code in codes:
            raise ValueError("Hierarchy codes must be nonempty unique strings")
        codes.add(code)
        if level is not None:
            levels[code] = level
    ranks_known = bool(codes) and len(levels) == len(codes)
    separators = sorted({char for code in codes for char in code if not char.isalnum() and not char.isspace()})
    patterns = {}
    diagnostics = []
    for separator in separators:
        edges = prefix_edges(codes, separator)
        if not edges:
            continue
        # A single separator must imply an acyclic ordering of the supplied levels.
        if ranks_known:
            rank_edges = {(levels[child], levels[parent]) for child, parent in edges}
            try:
                validate(set(levels.values()), rank_edges)
            except ValueError as error:
                diagnostics.append({"separator": separator, "rejected": str(error)})
                continue
        patterns[separator] = edges
        diagnostics.append({"separator": separator, "prefix_edges": len(edges)})

    if not patterns:
        return {"status": "no_pattern", "root": None, "unparented_codes": sorted(codes),
                "edges": [], "patterns": diagnostics}
    highest = max(map(len, patterns.values()))
    winners = [separator for separator, edges in patterns.items() if len(edges) == highest]
    edges = patterns[winners[0]]
    if any(patterns[separator] != edges for separator in winners):
        return {"status": "ambiguous_pattern", "root": None, "unparented_codes": sorted(codes),
                "edges": [], "patterns": diagnostics}

    roots = validate(codes, edges)
    root = roots[0] if len(roots) == 1 else None
    added = set()
    if root is None and ranks_known:
        root = root_from_levels(levels, edges, roots)
        if root is not None:
            added = {(child, root) for child in roots if child != root}
            roots = validate(codes, edges | added)
    return {
        "status": "tree_proposed" if root is not None else "partial_hierarchy",
        "root": root, "separators": winners, "unparented_codes": roots,
        "patterns": diagnostics,
        "edges": [{"child": child, "parent": parent,
                   "evidence": "level_structure" if (child, parent) in added else "longest_existing_prefix"}
                  for child, parent in sorted(edges | added)],
    }


