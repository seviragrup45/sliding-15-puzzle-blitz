import base64
import lzma
import os
import sys
import zlib


def _load_tables():
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "table.txt")
    with open(path, "r", encoding="ascii") as f:
        lines = [line.strip() for line in f if line.strip()]
    flt = [{"id": lzma.FILTER_LZMA2, "preset": 7 | lzma.PRESET_EXTREME}]
    d6r = lzma.decompress(base64.b64decode(lines[0]), format=lzma.FORMAT_RAW, filters=flt)
    d6x = lzma.decompress(base64.b64decode(lines[1]), format=lzma.FORMAT_RAW, filters=flt)
    d6t = lzma.decompress(base64.b64decode(lines[2]), format=lzma.FORMAT_RAW, filters=flt)
    d3b = zlib.decompress(base64.b64decode(lines[3]))
    d3x = zlib.decompress(base64.b64decode(lines[4]))
    d3d = zlib.decompress(base64.b64decode(lines[5]))
    return d6r, d6x, d6t, d3b, d3x, d3d


# Board geometry and D4 transforms
_ADJ = tuple(
    tuple(
        nb
        for nb in (
            p - 4 if (p >> 2) > 0 else -1,
            p + 4 if (p >> 2) < 3 else -1,
            p - 1 if (p & 3) > 0 else -1,
            p + 1 if (p & 3) < 3 else -1,
        )
        if nb >= 0
    )
    for p in range(16)
)
_MANH = tuple(
    None if t == 0 else tuple(abs((p >> 2) - ((t - 1) >> 2)) + abs((p & 3) - ((t - 1) & 3)) for p in range(16))
    for t in range(16)
)
_ID = tuple(range(16))
_HF = tuple(p ^ 3 for p in range(16))
_R180 = tuple(p ^ 15 for p in range(16))
_TR = tuple(((p & 3) << 2) | (p >> 2) for p in range(16))
_TR_HF = tuple(_TR[p] ^ 3 for p in range(16))
_TR_R180 = tuple(_TR[p] ^ 15 for p in range(16))
_AD = tuple(_TR[p] ^ 15 for p in range(16))

# Fast byte -> doubled nibble tables (nibbles store delta >> 1)
_NHI = tuple((x >> 4) << 1 for x in range(256))
_NLO = tuple((x & 15) << 1 for x in range(256))

# Bit helpers and 3-tile prefix rank/mask tables for fast full-6r lookup
_BIT = tuple(1 << i for i in range(16))
_LOW = tuple((1 << i) - 1 for i in range(16))
_P012 = [0] * 4096
_P012M = [0] * 4096
for _a in range(16):
    _ra = _a * 196560
    _ba = _BIT[_a]
    for _b in range(16):
        if _a == _b:
            continue
        _rb = _ra + (_b - (_a < _b)) * 13104
        _bab = _ba | _BIT[_b]
        _ab = (_a << 8) | (_b << 4)
        for _c in range(16):
            if _c == _a or _c == _b:
                continue
            _k = _ab | _c
            _P012[_k] = _rb + (_c - (_a < _c) - (_b < _c)) * 936
            _P012M[_k] = _bab | _BIT[_c]
_P012 = tuple(_P012)
_P012M = tuple(_P012M)


def _build_pair_table(xf):
    slot_of = {}
    slot = 0
    for a in range(16):
        for b in range(16):
            if a != b and a <= xf[b]:
                slot_of[(a, b)] = slot * 13104
                slot += 1
    tbl = [0] * 256
    for a in range(16):
        for b in range(16):
            if a == b:
                continue
            key = (a << 4) | b
            if a <= xf[b]:
                tbl[key] = slot_of[(a, b)]
            else:
                tbl[key] = -slot_of[(xf[b], xf[a])] - 1
    return tuple(tbl)


_PAIR_X = _build_pair_table(_HF)
_PAIR_T = _build_pair_table(_AD)

# 15 sub-pattern groups across 5 complete 6-6-3 partitions:
#   Partition 0 (6r):  groups 0, 1, 2
#   Partition 1 (6rT): groups 3, 4, 5
#   Partition 2 (6x):  groups 6, 7, 8
#   Partition 3 (6xT): groups 9, 10, 11
#   Partition 4 (6t):  groups 12, 13, 14
# kind: 0=d6r full, 1=d6x half, 2=d6t half, 3=d3b, 4=d3x, 5=d3d
_GROUPS = (
    # 6r
    ((1, 2, 5, 6, 9, 10), _ID, 0),
    ((4, 3, 8, 7, 12, 11), _HF, 0),
    ((13, 14, 15), _ID, 3),
    # 6rT
    ((1, 5, 2, 6, 3, 7), _TR, 0),
    ((13, 9, 14, 10, 15, 11), _TR_HF, 0),
    ((4, 8, 12), _TR, 3),
    # 6x
    ((2, 3, 5, 6, 7, 8), _ID, 1),
    ((15, 14, 12, 11, 10, 9), _R180, 1),
    ((1, 4, 13), _ID, 4),
    # 6xT
    ((5, 9, 2, 6, 10, 14), _TR, 1),
    ((12, 8, 15, 11, 7, 3), _TR_R180, 1),
    ((1, 13, 4), _TR, 4),
    # 6t
    ((3, 8, 4, 7, 2, 12), _ID, 2),
    ((9, 14, 13, 10, 5, 15), _TR, 2),
    ((1, 6, 11), _ID, 5),
)

# Per-tile metadata: for each of the 5 partitions, (group_id, slot, xf, kind)
_TILE_MAP = [[None] * 5 for _ in range(16)]
for _gi, (_tiles, _xf, _kind) in enumerate(_GROUPS):
    _pi = _gi // 3
    for _slot, _t in enumerate(_tiles):
        _TILE_MAP[_t][_pi] = (_gi, _slot, _xf, _kind)
_TILE_MAP = tuple(tuple(row) for row in _TILE_MAP)


def solve_board(init_board, d6r, d6x, d6t, d3b, d3x, d3d):
    board = list(init_board)
    pos = [0] * 16
    blank = 0
    md = 0
    manh = _MANH
    for i in range(16):
        t = board[i]
        pos[t] = i
        if t == 0:
            blank = i
        else:
            md += manh[t][i]
    if md == 0:
        return 0

    adj = _ADJ
    ad = _AD
    nhi = _NHI
    nlo = _NLO
    pair_x = _PAIR_X
    pair_t = _PAIR_T
    bit = _BIT
    low = _LOW
    p012 = _P012
    p012m = _P012M
    tmap = _TILE_MAP
    tm0 = tuple(tmap[t][0] if t else None for t in range(16))
    tm1 = tuple(tmap[t][1] if t else None for t in range(16))
    tm2 = tuple(tmap[t][2] if t else None for t in range(16))
    tm3 = tuple(tmap[t][3] if t else None for t in range(16))
    tm4 = tuple(tmap[t][4] if t else None for t in range(16))

    # Initialize transformed position lists and deltas for all 15 sub-patterns
    gp = []
    gd = [0] * 15
    for gi, (tiles, xf, kind) in enumerate(_GROUPS):
        p = [xf[pos[t]] for t in tiles]
        gp.append(p)
        if kind == 0:
            p0, p1, p2, p3, p4, p5 = p
            q1 = p1 - (p0 < p1)
            q2 = p2 - (p0 < p2) - (p1 < p2)
            q3 = p3 - (p0 < p3) - (p1 < p3) - (p2 < p3)
            q4 = p4 - (p0 < p4) - (p1 < p4) - (p2 < p4) - (p3 < p4)
            q5 = p5 - (p0 < p5) - (p1 < p5) - (p2 < p5) - (p3 < p5) - (p4 < p5)
            bval = d6r[p0 * 196560 + q1 * 13104 + q2 * 936 + q3 * 72 + q4 * 6 + (q5 >> 1)]
            gd[gi] = nlo[bval] if (q5 & 1) else nhi[bval]
        elif kind == 1:
            p0, p1, p2, p3, p4, p5 = p
            base = pair_x[(p0 << 4) | p1]
            if base < 0:
                base = -base - 1
                p0, p1, p2, p3, p4, p5 = p1 ^ 3, p0 ^ 3, p5 ^ 3, p4 ^ 3, p3 ^ 3, p2 ^ 3
            q2 = p2 - (p0 < p2) - (p1 < p2)
            q3 = p3 - (p0 < p3) - (p1 < p3) - (p2 < p3)
            q4 = p4 - (p0 < p4) - (p1 < p4) - (p2 < p4) - (p3 < p4)
            q5 = p5 - (p0 < p5) - (p1 < p5) - (p2 < p5) - (p3 < p5) - (p4 < p5)
            bval = d6x[base + q2 * 936 + q3 * 72 + q4 * 6 + (q5 >> 1)]
            gd[gi] = nlo[bval] if (q5 & 1) else nhi[bval]
        elif kind == 2:
            p0, p1, p2, p3, p4, p5 = p
            base = pair_t[(p0 << 4) | p1]
            if base < 0:
                base = -base - 1
                p0, p1, p2, p3, p4, p5 = ad[p1], ad[p0], ad[p2], ad[p3], ad[p5], ad[p4]
            q2 = p2 - (p0 < p2) - (p1 < p2)
            q3 = p3 - (p0 < p3) - (p1 < p3) - (p2 < p3)
            q4 = p4 - (p0 < p4) - (p1 < p4) - (p2 < p4) - (p3 < p4)
            q5 = p5 - (p0 < p5) - (p1 < p5) - (p2 < p5) - (p3 < p5) - (p4 < p5)
            bval = d6t[base + q2 * 936 + q3 * 72 + q4 * 6 + (q5 >> 1)]
            gd[gi] = nlo[bval] if (q5 & 1) else nhi[bval]
        elif kind == 3:
            p0, p1, p2 = p
            gd[gi] = d3b[p0 * 210 + (p1 - (p0 < p1)) * 14 + (p2 - (p0 < p2) - (p1 < p2))]
        elif kind == 4:
            p0, p1, p2 = p
            gd[gi] = d3x[p0 * 210 + (p1 - (p0 < p1)) * 14 + (p2 - (p0 < p2) - (p1 < p2))]
        else:
            p0, p1, p2 = p
            gd[gi] = d3d[p0 * 210 + (p1 - (p0 < p1)) * 14 + (p2 - (p0 < p2) - (p1 < p2))]

    s0 = gd[0] + gd[1] + gd[2]
    s1 = gd[3] + gd[4] + gd[5]
    s2 = gd[6] + gd[7] + gd[8]
    s3 = gd[9] + gd[10] + gd[11]
    s4 = gd[12] + gd[13] + gd[14]

    def dfs(g, b, prev_b, cur_md, c0, c1, c2, c3, c4, bound):
        if cur_md == 0:
            return True
        g1 = g + 1
        rem_cap = bound - g1
        for nb in adj[b]:
            if nb == prev_b:
                continue
            tile = board[nb]
            mt = manh[tile]
            nmd = cur_md - mt[nb] + mt[b]
            if nmd > rem_cap:
                continue
            slack = rem_cap - nmd

            # Partition 0: 6r (incremental single-group lookup)
            g0, sl0, xf0, k0 = tm0[tile]
            pl0 = gp[g0]
            op0 = pl0[sl0]
            od0 = gd[g0]
            pl0[sl0] = xf0[b]
            if k0 == 0:
                p0, p1, p2, p3, p4, p5 = pl0
                pk = (p0 << 8) | (p1 << 4) | p2
                m = p012m[pk]
                q3 = p3 - (m & low[p3]).bit_count()
                m |= bit[p3]
                q4 = p4 - (m & low[p4]).bit_count()
                m |= bit[p4]
                q5 = p5 - (m & low[p5]).bit_count()
                bv = d6r[p012[pk] + q3 * 72 + q4 * 6 + (q5 >> 1)]
                nd0 = nlo[bv] if (q5 & 1) else nhi[bv]
            else:
                p0, p1, p2 = pl0
                nd0 = d3b[p0 * 210 + (p1 - (p0 < p1)) * 14 + (p2 - (p0 < p2) - (p1 < p2))]
            nc0 = c0 - od0 + nd0
            if nc0 > slack:
                pl0[sl0] = op0
                continue

            # Partition 1: 6rT
            g1i, sl1, xf1, k1 = tm1[tile]
            pl1 = gp[g1i]
            op1 = pl1[sl1]
            od1 = gd[g1i]
            pl1[sl1] = xf1[b]
            if k1 == 0:
                p0, p1, p2, p3, p4, p5 = pl1
                pk = (p0 << 8) | (p1 << 4) | p2
                m = p012m[pk]
                q3 = p3 - (m & low[p3]).bit_count()
                m |= bit[p3]
                q4 = p4 - (m & low[p4]).bit_count()
                m |= bit[p4]
                q5 = p5 - (m & low[p5]).bit_count()
                bv = d6r[p012[pk] + q3 * 72 + q4 * 6 + (q5 >> 1)]
                nd1 = nlo[bv] if (q5 & 1) else nhi[bv]
            else:
                p0, p1, p2 = pl1
                nd1 = d3b[p0 * 210 + (p1 - (p0 < p1)) * 14 + (p2 - (p0 < p2) - (p1 < p2))]
            nc1 = c1 - od1 + nd1
            if nc1 > slack:
                pl0[sl0] = op0
                pl1[sl1] = op1
                continue

            # Partition 2: 6x
            g2i, sl2, xf2, k2 = tm2[tile]
            pl2 = gp[g2i]
            op2 = pl2[sl2]
            od2 = gd[g2i]
            pl2[sl2] = xf2[b]
            if k2 == 1:
                p0, p1, p2, p3, p4, p5 = pl2
                base = pair_x[(p0 << 4) | p1]
                if base < 0:
                    base = -base - 1
                    p0, p1, p2, p3, p4, p5 = p1 ^ 3, p0 ^ 3, p5 ^ 3, p4 ^ 3, p3 ^ 3, p2 ^ 3
                q2 = p2 - (p0 < p2) - (p1 < p2)
                q3 = p3 - (p0 < p3) - (p1 < p3) - (p2 < p3)
                q4 = p4 - (p0 < p4) - (p1 < p4) - (p2 < p4) - (p3 < p4)
                q5 = p5 - (p0 < p5) - (p1 < p5) - (p2 < p5) - (p3 < p5) - (p4 < p5)
                bv = d6x[base + q2 * 936 + q3 * 72 + q4 * 6 + (q5 >> 1)]
                nd2 = nlo[bv] if (q5 & 1) else nhi[bv]
            else:
                p0, p1, p2 = pl2
                nd2 = d3x[p0 * 210 + (p1 - (p0 < p1)) * 14 + (p2 - (p0 < p2) - (p1 < p2))]
            nc2 = c2 - od2 + nd2
            if nc2 > slack:
                pl0[sl0] = op0
                pl1[sl1] = op1
                pl2[sl2] = op2
                continue

            # Partition 3: 6xT
            g3i, sl3, xf3, k3 = tm3[tile]
            pl3 = gp[g3i]
            op3 = pl3[sl3]
            od3 = gd[g3i]
            pl3[sl3] = xf3[b]
            if k3 == 1:
                p0, p1, p2, p3, p4, p5 = pl3
                base = pair_x[(p0 << 4) | p1]
                if base < 0:
                    base = -base - 1
                    p0, p1, p2, p3, p4, p5 = p1 ^ 3, p0 ^ 3, p5 ^ 3, p4 ^ 3, p3 ^ 3, p2 ^ 3
                q2 = p2 - (p0 < p2) - (p1 < p2)
                q3 = p3 - (p0 < p3) - (p1 < p3) - (p2 < p3)
                q4 = p4 - (p0 < p4) - (p1 < p4) - (p2 < p4) - (p3 < p4)
                q5 = p5 - (p0 < p5) - (p1 < p5) - (p2 < p5) - (p3 < p5) - (p4 < p5)
                bv = d6x[base + q2 * 936 + q3 * 72 + q4 * 6 + (q5 >> 1)]
                nd3 = nlo[bv] if (q5 & 1) else nhi[bv]
            else:
                p0, p1, p2 = pl3
                nd3 = d3x[p0 * 210 + (p1 - (p0 < p1)) * 14 + (p2 - (p0 < p2) - (p1 < p2))]
            nc3 = c3 - od3 + nd3
            if nc3 > slack:
                pl0[sl0] = op0
                pl1[sl1] = op1
                pl2[sl2] = op2
                pl3[sl3] = op3
                continue

            # Partition 4: 6t
            g4i, sl4, xf4, k4 = tm4[tile]
            pl4 = gp[g4i]
            op4 = pl4[sl4]
            od4 = gd[g4i]
            pl4[sl4] = xf4[b]
            if k4 == 2:
                p0, p1, p2, p3, p4, p5 = pl4
                base = pair_t[(p0 << 4) | p1]
                if base < 0:
                    base = -base - 1
                    p0, p1, p2, p3, p4, p5 = ad[p1], ad[p0], ad[p2], ad[p3], ad[p5], ad[p4]
                q2 = p2 - (p0 < p2) - (p1 < p2)
                q3 = p3 - (p0 < p3) - (p1 < p3) - (p2 < p3)
                q4 = p4 - (p0 < p4) - (p1 < p4) - (p2 < p4) - (p3 < p4)
                q5 = p5 - (p0 < p5) - (p1 < p5) - (p2 < p5) - (p3 < p5) - (p4 < p5)
                bv = d6t[base + q2 * 936 + q3 * 72 + q4 * 6 + (q5 >> 1)]
                nd4 = nlo[bv] if (q5 & 1) else nhi[bv]
            else:
                p0, p1, p2 = pl4
                nd4 = d3d[p0 * 210 + (p1 - (p0 < p1)) * 14 + (p2 - (p0 < p2) - (p1 < p2))]
            nc4 = c4 - od4 + nd4
            if nc4 > slack:
                pl0[sl0] = op0
                pl1[sl1] = op1
                pl2[sl2] = op2
                pl3[sl3] = op3
                pl4[sl4] = op4
                continue

            gd[g0] = nd0
            gd[g1i] = nd1
            gd[g2i] = nd2
            gd[g3i] = nd3
            gd[g4i] = nd4
            board[b] = tile
            board[nb] = 0
            if dfs(g1, nb, b, nmd, nc0, nc1, nc2, nc3, nc4, bound):
                return True
            board[nb] = tile
            board[b] = 0
            gd[g0] = od0
            gd[g1i] = od1
            gd[g2i] = od2
            gd[g3i] = od3
            gd[g4i] = od4
            pl0[sl0] = op0
            pl1[sl1] = op1
            pl2[sl2] = op2
            pl3[sl3] = op3
            pl4[sl4] = op4
        return False

    h0 = md + max(s0, s1, s2, s3, s4)
    bp = ((blank >> 2) + (blank & 3)) & 1
    if (h0 & 1) != bp:
        h0 += 1
    for bound in range(h0, 81, 2):
        if dfs(0, blank, -1, md, s0, s1, s2, s3, s4, bound):
            return bound
    return -1


def main():
    in_dir = sys.argv[1] if len(sys.argv) > 1 else "/input"
    out_dir = sys.argv[2] if len(sys.argv) > 2 else "/output"
    os.makedirs(out_dir, exist_ok=True)

    in_files = [f for f in os.listdir(in_dir) if f.endswith(".in")]
    if len(in_files) != 1:
        raise RuntimeError(f"Expected 1 .in file in {in_dir}, found {in_files}")
    in_name = in_files[0]
    in_path = os.path.join(in_dir, in_name)
    out_path = os.path.join(out_dir, in_name[:-3] + ".out")

    d6r, d6x, d6t, d3b, d3x, d3d = _load_tables()

    with open(in_path, "r", encoding="ascii") as f:
        nums = [int(tok) for tok in f.read().split()]
    n_boards = len(nums) // 16
    answers = [str(solve_board(nums[i * 16 : (i + 1) * 16], d6r, d6x, d6t, d3b, d3x, d3d)) for i in range(n_boards)]

    with open(out_path, "w", encoding="ascii") as f:
        f.write("\n".join(answers) + "\n")


if __name__ == "__main__":
    main()
