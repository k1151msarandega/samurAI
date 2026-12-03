#!/usr/bin/env python3
"""Download the open datasets the graph builder uses into data/raw/ (skips files already present; --force to refresh)."""
import sys, urllib.request
from pathlib import Path

HPO = "https://github.com/obophenotype/human-phenotype-ontology/releases/latest/download/"
MONDO = "https://github.com/monarch-initiative/mondo/releases/latest/download/"
REACTOME = "https://reactome.org/download/current/"
CLINVAR = "https://ftp.ncbi.nlm.nih.gov/pub/clinvar/vcf_GRCh38/"  # ~180 MB
ORPHADATA = "https://www.orphadata.com/data/xml/"
RAW = Path(__file__).resolve().parent.parent / "data/raw"
RAW.mkdir(parents=True, exist_ok=True)
force = "--force" in sys.argv
for base, name in ((HPO, "phenotype.hpoa"), (HPO, "genes_to_phenotype.txt"), (MONDO, "mondo.obo"),
                   (REACTOME, "NCBI2Reactome_All_Levels.txt"), (CLINVAR, "clinvar.vcf.gz"), (ORPHADATA, "en_product9_prev.xml")):
    if (RAW / name).exists() and not force:
        print("have", name); continue
    print("downloading", name)
    try:
        urllib.request.urlretrieve(base + name, RAW / name)
    except Exception as e:
        print(f"  ! {name}: {e}")
print("done")
