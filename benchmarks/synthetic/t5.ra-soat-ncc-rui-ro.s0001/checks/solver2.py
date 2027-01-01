"""Tính riêng từ hai trang PDF, thư 2076 và các dòng khớp hoặc gần khớp trên hai trang danh mục."""
A = "4013143937 6960924360 4867578371 6903827170 6360715608 0248595766 6973447303 4414730519".split()
B = "0740502061 6429991395 3961299937 8723874648 4515674447".split()
# Mã nhà cung cấp, mã số thuế, TT. Bỏ các dòng không liên quan.
ROWS = """
105 6429991395 NG
109 4013143937 DD
114 6727627240 DD
117 6960942360 DD
122 4867578371 DD
126 6360715608 NG
131 6903827170 DD
137 0248595766 DD
141 3961299937 DD
143 4414730519 CT
146 4515674447 CT
152 0740502061 DD
154 6903827170-001 DD
"""


def solve():
    corrected = B.copy()
    corrected[2] = "6727627240"
    policy = dict.fromkeys(A, "NG") | dict.fromkeys(corrected, "CT")
    changes, seen = {}, set()
    for line in ROWS.strip().splitlines():
        code, tax, state = line.split()
        tax = tax.split("-")[0]
        seen.add(tax)
        target = "CT" if code == "137" else policy.get(tax)
        if target and state not in ("NG", target):
            changes["NCC-" + code] = {"NG": "Ngừng giao dịch", "CT": "Chờ thẩm định"}[target]
    return {"da_doi": changes, "khong_co_trong_danh_muc": sorted(set(policy) - seen)}
