from review import prepare
from virtual import VirtualImage

v = VirtualImage("Extended")
markers = [
    "DNA_1",
    "KERATIN",
    "CD45",
    "SMA",
    "CD4",
    "CD8A",
    "CD14",
    "ECAD",
    "CD3D",
    "CD31",
    "CD163",
    "FOXP3",
    "IBA1",
]
order = [v.names.index(n) for n in markers] + [
    i for i, n in enumerate(v.names) if n not in markers
]
print(prepare(v, 4, order, "Exemplar-002 · CyCIF · 10 cycles"))
