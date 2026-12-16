"""
실제 업로드된 4개 래더 CSV를 OUT/SET/RST 기준 조건트리로 파싱.
표준 미쓰비시 instruction-list 스택 규칙을 단순화해서 구현 (데모 목적).
"""
import csv
import json
import re
import uuid

FILES = [
    ("AUTO", "01AUTO.csv", "/home/claude/01AUTO_utf8.csv"),
    ("MAIN", "01_MAIN.csv", "/home/claude/01_MAIN_utf8.csv"),
    ("ALARM", "02_ALARM.csv", "/home/claude/02_ALARM_utf8.csv"),
    ("DATA", "03_DATA.csv", "/home/claude/03_DATA_utf8.csv"),
]

COMPARE_OPS = {"AND=", "AND<>", "AND>", "AND<", "AND>=", "AND<=",
               "LD=", "LD<>", "LD>", "LD<", "LD>=", "LD<=",
               "OR=", "OR<>", "OR>", "OR<", "OR>=", "OR<=",
               "ANDD<>", "ORD<>", "LDD<>"}
SKIP_INSTR = {"MOV", "MOVP", "FMOV", "FMOVP", "PLS", "INCP", "+P", "*", "BIN",
              "-", "BSFLP", "END"}


def leaf(device, negated=False, kind="CONTACT"):
    return {"id": str(uuid.uuid4())[:8], "type": "NOT_CONTACT" if negated and kind == "CONTACT" else kind,
            "device": device, "children": []}


def combine(op, a, b):
    return {"id": str(uuid.uuid4())[:8], "type": op, "device": None, "children": [a, b]}


def parse_category(rows):
    """rows: list of (step_no, line_stmt, instr, device) -> list of output dicts"""
    outputs = []
    result_stack = []
    mps_stack = []
    current_section = ""

    i = 0
    n = len(rows)
    while i < n:
        step_no, line_stmt, instr, device = rows[i]
        if line_stmt and not instr:
            current_section = line_stmt
            i += 1
            continue
        if not instr:
            i += 1
            continue

        if instr in ("LD", "LDI"):
            result_stack.append(leaf(device, negated=(instr == "LDI")))
        elif instr in ("AND", "ANI"):
            top = result_stack.pop() if result_stack else leaf(device)
            node = leaf(device, negated=(instr == "ANI"))
            result_stack.append(combine("AND", top, node))
        elif instr in ("OR", "ORI"):
            top = result_stack.pop() if result_stack else leaf(device)
            node = leaf(device, negated=(instr == "ORI"))
            result_stack.append(combine("OR", top, node))
        elif instr == "ANB":
            if len(result_stack) >= 2:
                b = result_stack.pop(); a = result_stack.pop()
                result_stack.append(combine("AND", a, b))
        elif instr == "ORB":
            if len(result_stack) >= 2:
                b = result_stack.pop(); a = result_stack.pop()
                result_stack.append(combine("OR", a, b))
        elif instr == "MPS":
            if result_stack:
                mps_stack.append(result_stack[-1])
        elif instr == "MRD":
            if mps_stack:
                result_stack.append(mps_stack[-1])
        elif instr == "MPP":
            if mps_stack:
                result_stack.append(mps_stack.pop())
        elif instr in ("OUT", "SET", "RST"):
            tree = result_stack[-1] if result_stack else leaf(device)
            outputs.append({
                "device": device, "control_type": instr,
                "section": current_section, "tree": tree,
            })
            result_stack = []
            mps_stack = []
        elif instr in COMPARE_OPS:
            operand1 = device
            operand2 = None
            if i + 1 < n and not rows[i + 1][2] and rows[i + 1][3]:
                operand2 = rows[i + 1][3]
                i += 1
            compare_text = f"{operand2 or ''} {instr[-2:] if instr[-2] in '<>=' else '='} {operand1}".strip()
            cmp_node = leaf(compare_text, kind="COMPARE")
            if instr.startswith("LD"):
                result_stack.append(cmp_node)
            elif instr.startswith("AND"):
                top = result_stack.pop() if result_stack else cmp_node
                result_stack.append(combine("AND", top, cmp_node))
            elif instr.startswith("OR"):
                top = result_stack.pop() if result_stack else cmp_node
                result_stack.append(combine("OR", top, cmp_node))
        elif instr in SKIP_INSTR:
            pass
        else:
            pass
        i += 1
    return outputs


all_outputs = []
for cat_code, cat_name, path in FILES:
    with open(path, encoding="utf-8") as f:
        reader = csv.reader(f, delimiter="\t")
        header_seen = False
        rows = []
        for row in reader:
            if len(row) < 4:
                continue
            if row[0] == "Step No.":
                header_seen = True
                continue
            if not header_seen:
                continue
            step_no, line_stmt, instr, device = row[0], row[1], row[2], row[3]
            rows.append((step_no, line_stmt, instr, device))
    outs = parse_category(rows)
    for o in outs:
        o["category_code"] = cat_code
        o["category_name"] = cat_name
    all_outputs.extend(outs)
    print(f"{cat_name}: {len(outs)}개 출력(OUT/SET/RST) 파싱됨")

print(f"\n총 {len(all_outputs)}개 출력")

# device -> [{control_type, category_code, category_name, section, tree}]
device_index = {}
for o in all_outputs:
    device_index.setdefault(o["device"], []).append({
        "control_type": o["control_type"],
        "category_code": o["category_code"],
        "category_name": o["category_name"],
        "section": o["section"],
        "tree": o["tree"],
    })

with open("/home/claude/demo_v1/device_index.json", "w", encoding="utf-8") as f:
    json.dump(device_index, f, ensure_ascii=False, indent=1)

print(f"고유 디바이스 수: {len(device_index)}")

# 확인용 — M601, M100, M1, M116 출력
for d in ["M601", "M100", "M1", "M116", "M10", "M50", "M40"]:
    if d in device_index:
        print(f"\n--- {d} ---")
        for e in device_index[d]:
            print(f"  {e['control_type']} [{e['category_name']}/{e['section']}]")
