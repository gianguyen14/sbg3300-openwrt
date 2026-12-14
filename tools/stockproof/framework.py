# SPDX-License-Identifier: GPL-2.0-or-later
"""Khung test: mỗi test nêu minh chứng và phải báo sai với mẫu cố ý làm hỏng."""
import copy
import traceback
from dataclasses import dataclass, field

CHECKS = []
PASS, FAIL, UNPROVEN = "PASS", "FAIL", "CHƯA CHỨNG MINH"


@dataclass
class Row:
    where: str          # vị trí trong firmware gốc
    stock: object       # giá trị đọc từ firmware gốc
    build: object       # giá trị của bản build
    ok: bool


@dataclass
class Check:
    level: str
    id: str
    title: str
    evidence: str
    fn: object
    needs: tuple
    mutants: list = field(default_factory=list)


def check(level, cid, title, evidence, needs=()):
    def deco(fn):
        CHECKS.append(Check(level, cid, title, evidence, fn, tuple(needs)))
        fn.check = CHECKS[-1]
        return fn
    return deco


def mutant(fn, name):
    """Đăng ký mẫu hỏng: hàm nhận ctx bản sao và làm hỏng nó."""
    def deco(g):
        fn.check.mutants.append((name, g))
        return g
    return deco


class Ctx:
    """Bản build đang kiểm. Thuộc tính thiếu = None."""

    def __init__(self, **kw):
        self.__dict__.update(kw)

    def clone(self, **kw):
        c = copy.copy(self)
        c.__dict__ = {k: v for k, v in self.__dict__.items() if not k.startswith("_")}
        c.__dict__.update(kw)
        return c


def run(ctx, levels=None):
    """Trả [(Check, trạng thái, Row|None, ghi chú, [(mẫu hỏng, bị chặn?)])]."""
    out = []
    for c in CHECKS:
        if levels and c.level not in levels:
            continue
        miss = [n for n in c.needs if getattr(ctx, n, None) is None]
        if miss:
            out.append((c, UNPROVEN, None, "thiếu đầu vào: " + ", ".join(miss), []))
            continue
        try:
            row = c.fn(ctx)
            state, note = (PASS if row.ok else FAIL), ""
        except Exception as e:
            row, state = None, FAIL
            note = f"{type(e).__name__}: {e}"
            if getattr(ctx, "debug", False):
                traceback.print_exc()
        muts = []
        if state == PASS:
            for name, g in c.mutants:
                try:
                    bad = ctx.clone()
                    bad = g(bad) or bad
                    caught = not c.fn(bad).ok
                except (AttributeError, NameError, TypeError, ImportError):
                    caught = False      # lỗi của chính test, không phải phát hiện
                except Exception:
                    caught = True
                muts.append((name, caught))
            if not muts:
                state, note = FAIL, "test không có mẫu hỏng để tự kiểm"
            elif not all(x for _, x in muts):
                state, note = FAIL, "test không phát hiện được mẫu hỏng"
        out.append((c, state, row, note, muts))
    return out


def short(v, n=90):
    s = str(v).replace("|", "\\|").replace("\n", " ")
    return s if len(s) <= n else s[:n - 1] + "…"


def report(results, header):
    L = [header, "",
         "| Mức | Mã | Nội dung | Kết quả | Vị trí trong firmware gốc | Giá trị gốc | Bản build | Mẫu hỏng bị chặn |",
         "|---|---|---|---|---|---|---|---|"]
    for c, st, row, note, muts in results:
        m = "<br>".join(("✔ " if k else "✘ ") + n for n, k in muts)
        L.append(f"| {c.level} | {c.id} | {c.title} ({c.evidence}) | **{st}**"
                 f"{' – ' + short(note, 200) if note else ''} | "
                 f"{short(row.where, 200) if row else ''} | {short(row.stock) if row else ''} | "
                 f"{short(row.build) if row else ''} | {m} |")
    return "\n".join(L) + "\n"
