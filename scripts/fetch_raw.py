#!/usr/bin/env python3
"""Download the two HPO files the graph builder needs (~55 MB, latest HPO release)."""
import urllib.request
from pathlib import Path

BASE = "https://github.com/obophenotype/human-phenotype-ontology/releases/latest/download/"
RAW = Path(__file__).resolve().parent.parent / "data/raw"
RAW.mkdir(parents=True, exist_ok=True)
for name in ("phenotype.hpoa", "genes_to_phenotype.txt"):
    print("downloading", name)
    urllib.request.urlretrieve(BASE + name, RAW / name)
print("done")
