"""Slice definition: lysosomal storage diseases (LSDs), defined by gene.

IMPORTANT: gene -> mechanism assignments below are TEAM-CURATED from standard lysosomal
biology. They are labelled evidence_type="curated" in the graph (not extracted claims).
Review them with a domain expert before presenting them as findings. Some genes fit more
than one class (e.g. GLB1 also affects keratan sulfate); we pick the primary one.
"""

MECHANISMS = {
    "MECH:SPHINGOLIPID": "Sphingolipid & glycolipid degradation block",
    "MECH:GAG": "Glycosaminoglycan (mucopolysaccharide) degradation block",
    "MECH:GLYCOPROTEIN": "Glycoprotein & oligosaccharide degradation block",
    "MECH:GLYCOGEN": "Lysosomal glycogen degradation block",
    "MECH:CHOLESTEROL": "Cholesterol & lipid trafficking / hydrolysis",
    "MECH:TARGETING": "Lysosomal enzyme targeting (mannose-6-phosphate pathway)",
    "MECH:TRANSPORT": "Lysosomal membrane transport & channels",
    "MECH:NCL_SOLUBLE": "Neuronal ceroid lipofuscinosis: soluble lysosomal proteins",
    "MECH:NCL_MEMBRANE": "Neuronal ceroid lipofuscinosis: membrane & trafficking proteins",
    "MECH:SULFATASE_ACT": "Sulfatase activation",
}

_G = {
    "MECH:SPHINGOLIPID": "GBA1 GLA GLB1 HEXA HEXB GM2A GALC ARSA PSAP SMPD1 ASAH1",
    "MECH:GAG": "IDUA IDS SGSH NAGLU HGSNAT GNS GALNS ARSB GUSB",
    "MECH:GLYCOPROTEIN": "MAN2B1 MANBA FUCA1 AGA NEU1 CTSA NAGA",
    "MECH:GLYCOGEN": "GAA",
    "MECH:CHOLESTEROL": "NPC1 NPC2 LIPA",
    "MECH:TARGETING": "GNPTAB GNPTG",
    "MECH:TRANSPORT": "CTNS SLC17A5 MCOLN1",
    "MECH:NCL_SOLUBLE": "PPT1 TPP1 CTSD CTSF GRN",
    "MECH:NCL_MEMBRANE": "CLN3 CLN5 CLN6 CLN8 MFSD8 DNAJC5 ATP13A2",
    "MECH:SULFATASE_ACT": "SUMF1",
}
GENE_MECH = {g: m for m, genes in _G.items() for g in genes.split()}

# Common names families actually search for -> helps synonym resolution (Devon's 2 a.m. search)
ALIASES = {
    "GBA1": ["Gaucher disease", "GBA"],
    "GLA": ["Fabry disease", "Anderson-Fabry"],
    "GLB1": ["GM1 gangliosidosis", "Morquio B", "MPS IVB"],
    "HEXA": ["Tay-Sachs disease", "GM2 gangliosidosis"],
    "HEXB": ["Sandhoff disease", "GM2 gangliosidosis"],
    "GM2A": ["GM2 activator deficiency", "AB variant"],
    "GALC": ["Krabbe disease", "globoid cell leukodystrophy"],
    "ARSA": ["Metachromatic leukodystrophy", "MLD"],
    "PSAP": ["Prosaposin deficiency", "saposin deficiency"],
    "SMPD1": ["Niemann-Pick disease type A", "Niemann-Pick disease type B", "ASMD"],
    "ASAH1": ["Farber disease"],
    "IDUA": ["Hurler syndrome", "Scheie syndrome", "MPS I"],
    "IDS": ["Hunter syndrome", "MPS II"],
    "SGSH": ["Sanfilippo syndrome A", "MPS IIIA"],
    "NAGLU": ["Sanfilippo syndrome B", "MPS IIIB"],
    "HGSNAT": ["Sanfilippo syndrome C", "MPS IIIC"],
    "GNS": ["Sanfilippo syndrome D", "MPS IIID"],
    "GALNS": ["Morquio A", "MPS IVA"],
    "ARSB": ["Maroteaux-Lamy syndrome", "MPS VI"],
    "GUSB": ["Sly syndrome", "MPS VII"],
    "MAN2B1": ["Alpha-mannosidosis"],
    "MANBA": ["Beta-mannosidosis"],
    "FUCA1": ["Fucosidosis"],
    "AGA": ["Aspartylglucosaminuria"],
    "NEU1": ["Sialidosis"],
    "CTSA": ["Galactosialidosis"],
    "NAGA": ["Schindler disease", "Kanzaki disease"],
    "GAA": ["Pompe disease", "glycogen storage disease type II", "acid maltase deficiency"],
    "NPC1": ["Niemann-Pick disease type C", "NPC"],
    "NPC2": ["Niemann-Pick disease type C", "NPC"],
    "LIPA": ["Wolman disease", "cholesteryl ester storage disease", "LAL deficiency"],
    "GNPTAB": ["Mucolipidosis II", "Mucolipidosis III", "I-cell disease"],
    "GNPTG": ["Mucolipidosis III gamma"],
    "CTNS": ["Cystinosis"],
    "SLC17A5": ["Salla disease", "sialic acid storage disease"],
    "MCOLN1": ["Mucolipidosis IV", "ML4"],
    "PPT1": ["Batten disease", "CLN1", "NCL"],
    "TPP1": ["Batten disease", "CLN2", "NCL"],
    "CTSD": ["Batten disease", "CLN10", "NCL"],
    "CTSF": ["Kufs disease", "CLN13", "NCL"],
    "GRN": ["CLN11", "progranulin", "NCL"],
    "CLN3": ["Batten disease", "juvenile NCL"],
    "CLN5": ["Batten disease", "NCL"],
    "CLN6": ["Batten disease", "Kufs disease", "NCL"],
    "CLN8": ["Batten disease", "NCL"],
    "MFSD8": ["Batten disease", "CLN7", "NCL"],
    "DNAJC5": ["Kufs disease", "CLN4", "NCL"],
    "ATP13A2": ["CLN12", "Kufor-Rakeb syndrome"],
    "SUMF1": ["Multiple sulfatase deficiency"],
}
