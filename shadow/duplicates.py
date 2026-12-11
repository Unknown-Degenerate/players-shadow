"""Exact radius-three Hamming lookup using four disjoint 16-bit buckets."""
from collections import defaultdict

class DuplicateIndex:
    def __init__(self, entries=()):
        self.exact = set()
        self.buckets = defaultdict(set)
        for sha, dh in entries: self.add(sha, dh)

    def add(self, sha, dh):
        if sha: self.exact.add(sha)
        if dh:
            value = int(dh,16)
            for i in range(4): self.buckets[i, (value >> (16*i)) & 65535].add(value)

    def near(self, dh):
        if not dh: return False
        value = int(dh,16)
        # At most three differing bits implies at least one identical block.
        return any((value ^ other).bit_count() <= 3 for i in range(4)
                   for other in self.buckets.get((i,(value >> (16*i)) & 65535), ()))


def groups(entries):
    """Connected components of exact SHA or radius-three dHash edges."""
    parent = list(range(len(entries)))
    def root(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i
    def join(i, j):
        a, b = root(i), root(j)
        parent[max(a,b)] = min(a,b)
    exact, hashes, buckets = {}, {}, defaultdict(set)
    for i, (sha, dh) in enumerate(entries):
        if sha in exact: join(i, exact[sha])
        else: exact[sha] = i
        v = int(dh, 16)
        if v in hashes: join(i, hashes[v]); continue
        candidates = set()
        for k in range(4): candidates.update(buckets[k, (v >> (16*k)) & 65535])
        for other in candidates:
            if (v ^ other).bit_count() <= 3: join(i, hashes[other])
        hashes[v] = i
        for k in range(4): buckets[k, (v >> (16*k)) & 65535].add(v)
    return [root(i) for i in range(len(entries))]


def verify_frames(dataset, sessions, out):
    from pathlib import Path
    from collections import Counter
    from .dataset import verify_dataset, canonical, partition
    from .ingest import safe, frame_info, digest
    from .publish import publish
    manifest, rows, labels = verify_dataset(dataset)
    root = Path(sessions).resolve()
    dest = Path(out).resolve()
    if any(dest.is_relative_to(p) for p in (root, Path(dataset).resolve())):
        raise ValueError('output inside input')
    entries, paths = [], []
    for row in rows:
        path = safe(root, str(Path(row['session_id']) / row['frame']))
        info = frame_info(path)
        if info['error'] or info['sha256'] != row['frame_sha256']:
            raise ValueError(f'frame verification failed: {row["sample_id"]}')
        entries.append((info['sha256'], info['dhash'])); paths.append(path)
    ids = groups(entries)
    assignments = partition(rows, manifest['seed'])
    memberships = defaultdict(set)
    for row, group in zip(rows, ids):
        memberships[group].add(assignments[row['sample_id']])
    result = []
    for row, label, group, (_, dh) in zip(rows, labels, ids, entries):
        parts = sorted(memberships[group])
        result.append({'sample_id':row['sample_id'], 'group':rows[group]['sample_id'],
                       'dhash':dh, 'partitions':parts,
                       'cross_boundary':len(parts)>1,
                       'recovery_candidate':label['exclusion']=='duplicate_quarantine' and len(parts)==1})
    if any(digest(p)!=sha for p,(sha,_) in zip(paths,entries)):
        raise ValueError('raw frames changed during verification')
    report = {'dataset_id':manifest['dataset_id'], 'frames':len(rows), 'groups':len(set(ids)),
              'cross_boundary_groups':sum(len(p)>1 for p in memberships.values()),
              'recovery_candidates':sum(r['recovery_candidate'] for r in result),
              'policy':'diagnostic only; no label or split changes', 'rows':result}
    publish(dest,[('duplicates.json',canonical(report)+'\n')]); return {k:v for k,v in report.items() if k!='rows'}
