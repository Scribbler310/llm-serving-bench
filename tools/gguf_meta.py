"""Read-only GGUF header reader. Prints one JSON line per file with key metadata."""
import json
import os
import struct
import sys

FT = {0:"F32",1:"F16",2:"Q4_0",3:"Q4_1",7:"Q8_0",8:"Q5_0",9:"Q5_1",10:"Q2_K",11:"Q3_K_S",12:"Q3_K_M",
      13:"Q3_K_L",14:"Q4_K_S",15:"Q4_K_M",16:"Q5_K_S",17:"Q5_K_M",18:"Q6_K",19:"IQ2_XXS",20:"IQ2_XS",
      21:"Q2_K_S",22:"IQ3_XS",23:"IQ3_XXS",24:"IQ1_S",25:"IQ4_NL",26:"IQ3_S",27:"IQ3_M",28:"IQ2_S",
      29:"IQ2_M",30:"IQ4_XS",31:"IQ1_M",32:"BF16",36:"TQ1_0",37:"TQ2_0",38:"MXFP4_MOE"}
SCAL = {0:"<B",1:"<b",2:"<H",3:"<h",4:"<I",5:"<i",6:"<f",7:"<?",10:"<Q",11:"<q",12:"<d"}

def rd(f, fmt):
    return struct.unpack(fmt, f.read(struct.calcsize(fmt)))[0]

def rstr(f):
    n = rd(f, "<Q")
    return f.read(n).decode("utf-8", "replace")

def rval(f, t, keep):
    if t in SCAL:
        return rd(f, SCAL[t])
    if t == 8:
        return rstr(f)
    if t == 9:
        et, n = rd(f, "<I"), rd(f, "<Q")
        if et in SCAL and not keep:
            f.seek(struct.calcsize(SCAL[et]) * n, 1)
            return f"<array {n}>"
        if et == 8 and not keep:
            for _ in range(n):
                f.seek(rd(f, "<Q"), 1)
            return f"<array {n}>"
        return [rval(f, et, keep) for _ in range(n)]
    raise ValueError(f"bad type {t}")

def meta(path):
    with open(path, "rb") as f:
        if f.read(4) != b"GGUF":
            return {"path": path, "error": "not GGUF"}
        _version, ntens, nkv = rd(f, "<I"), rd(f, "<Q"), rd(f, "<Q")
        kv = {}
        for _ in range(nkv):
            k = rstr(f)
            t = rd(f, "<I")
            kv[k] = rval(f, t, keep=False)
    arch = kv.get("general.architecture", "?")
    g = kv.get
    return {
        "path": path, "gb": round(os.path.getsize(path) / 1e9, 2), "arch": arch,
        "name": g("general.name"), "basename": g("general.basename"), "size_label": g("general.size_label"),
        "finetune": g("general.finetune"), "org": g("general.organization"),
        "license": g("general.license"), "file_type": FT.get(g("general.file_type"), g("general.file_type")),
        "ctx": g(f"{arch}.context_length"), "layers": g(f"{arch}.block_count"),
        "experts": g(f"{arch}.expert_count"), "experts_used": g(f"{arch}.expert_used_count"),
        "nextn": g(f"{arch}.nextn_predict_layers"), "tensors": ntens,
        "base_models": [kv.get(f"general.base_model.{i}.name") for i in range(int(g("general.base_model.count") or 0))],
    }

for p in sys.argv[1:]:
    try:
        print(json.dumps(meta(p)))
    except Exception as e:
        print(json.dumps({"path": p, "error": str(e)}))
