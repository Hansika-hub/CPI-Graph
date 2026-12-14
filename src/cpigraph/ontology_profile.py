"""Value evidence for many-to-one SQLite relationships."""
from collections import Counter, defaultdict


def quote(identifier):
    return '"' + identifier.replace('"', '""') + '"'


def profile(db, tables):
    columns = {}
    for table, schema in sorted(tables.items()):
        for column in schema:
            counts = Counter(value for (value,) in db.execute(f"select {quote(column)} from {quote(table)}"))
            nulls = counts.pop(None, 0)
            if len(counts) > 1:
                columns[table, column] = (counts, sum(counts.values()), nulls)

    keys = [(target, counts.keys(), row_count) for target, (counts, row_count, nulls) in columns.items()
            if not nulls and len(counts) == row_count]
    matches = defaultdict(list)
    for source, (counts, row_count, nulls) in sorted(columns.items()):
        if len(counts) == row_count:
            continue
        for target, target_values, target_count in keys:
            if source[0] == target[0] or not counts.keys() <= target_values:
                continue
            matches[source].append({
                "source": list(source),
                "target": list(target),
                "source_non_null_rows": row_count,
                "source_null_rows": nulls,
                "source_distinct_values": len(counts),
                "target_unique_non_null_rows": target_count,
                "target_value_coverage": len(counts) / target_count,
            })
    return [
        {**match, "status": "single_candidate" if len(options) == 1 else "ambiguous"}
        for options in matches.values()
        for match in sorted(options, key=lambda item: item["target"])
    ]

