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
