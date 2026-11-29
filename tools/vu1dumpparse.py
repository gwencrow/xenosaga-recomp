"""Parser for the A07F analyzer dump (F's own StaticBlock schedule and decoded usage per pair)."""
import re
from dataclasses import dataclass, field


@dataclass
class Usage:
    pipe: int
    lat: int
    vflat: int
    vilat: int
    vfw: tuple          # (reg, lanes)  lanes in F's lane bit order (x=8 .. w=1 as dest? see laneForComponent)
    vfr: list           # [(reg, lanes)]
    vir: int
    viw: int
    accr: int
    accw: int
    wq: int
    wp: int
    rclip: int
    wclip: int
    dbr: int
    res: int


@dataclass
class Pair:
    lower: int
    upper: int
    i: int
    e: int
    m: int
    d: int
    t: int
    shadow: int
    suppress: int
    U: Usage
    L: Usage


@dataclass
class Block:
    key: int
    start: int
    count: int
    last: int
    finalmax: int
    xgkick: int
    fdiv: int
    efuop: int
    efuentry: int
    size: int
    off: list = field(default_factory=list)
    plain: list = field(default_factory=list)
    livein: list = field(default_factory=list)   # (kind, reg, lanemask(bit c), offset)
    finalvf: list = field(default_factory=list)  # (reg, mask(bit c), [off c0..c3])
    finalw: list = field(default_factory=list)   # (kind, reg, lane, offset)
    pairs: list = field(default_factory=list)


def _usage(s):
    kv = {}
    parts = s.split(',')
    # format: pipe=..,lat=..,vflat=..,vilat=..,vfw=r/l,vfr=N[,r/l]*,vir=..,...
    i = 0
    while i < len(parts):
        k, v = parts[i].split('=')
        if k == 'vfr':
            n = int(v)
            kv['vfr'] = [tuple(map(int, parts[i + 1 + j].split('/'))) for j in range(n)]
            i += 1 + n
            continue
        kv[k] = v
        i += 1
    return Usage(int(kv['pipe']), int(kv['lat']), int(kv['vflat']), int(kv['vilat']),
                 tuple(map(int, kv['vfw'].split('/'))), kv['vfr'], int(kv['vir']), int(kv['viw']),
                 int(kv['accr']), int(kv['accw']), int(kv['wq']), int(kv['wp']), int(kv['rclip']),
                 int(kv['wclip']), int(kv['dbr']), int(kv['res']))


def parse(path):
    blocks = {}
    cur = None
    for line in open(path):
        line = line.rstrip('\n')
        if line.startswith('block '):
            f = line.split()
            kv = dict(x.split('=') for x in f[2:])
            cur = Block(int(f[1], 16), *(int(kv[k]) for k in
                        ('start', 'count', 'last', 'finalmax', 'xgkick', 'fdiv', 'efuop', 'efuentry', 'size')))
            blocks[cur.key] = cur
        elif line.startswith('off'):
            cur.off = [int(x) for x in line.split()[1:]]
        elif line.startswith('plain'):
            cur.plain = [int(x) for x in line.split()[1:]]
        elif line.startswith('livein'):
            cur.livein = [tuple(map(int, x.split(':'))) for x in line.split()[1:]]
        elif line.startswith('finalvf'):
            for x in line.split()[1:]:
                r, m, o = x.split(':')
                cur.finalvf.append((int(r), int(m), [int(y) for y in o.split(',')]))
        elif line.startswith('finalw'):
            cur.finalw = [tuple(map(int, x.split(':'))) for x in line.split()[1:]]
        elif line.startswith('pair '):
            m = re.match(r'pair (\d+) lower=(\w+) upper=(\w+) i=(\d) e=(\d) m=(\d) d=(\d) t=(\d) shadow=(\d+) suppress=(\d+) U:(\S+) L:(\S+)', line)
            g = m.groups()
            cur.pairs.append(Pair(int(g[1], 16), int(g[2], 16), int(g[3]), int(g[4]), int(g[5]), int(g[6]), int(g[7]),
                                  int(g[8]), int(g[9]), _usage(g[10]), _usage(g[11])))
    for b in blocks.values():
        assert len(b.off) == b.count == len(b.plain) == len(b.pairs), hex(b.key)
    return blocks


def parse_succ(paths):
    """Sum successor traces: returns (count{key}, edges{(a,b)}: [n, gap0, adj])."""
    count, edges = {}, {}
    for p in paths:
        for line in open(p):
            f = line.split()
            if not f or f[0].startswith('#'):
                continue
            if f[0] == 'count':
                count[int(f[1], 16)] = count.get(int(f[1], 16), 0) + int(f[2])
            elif f[0] == 'edge':
                k = (int(f[1], 16), int(f[2], 16))
                e = edges.setdefault(k, [0, 0, 0])
                e[0] += int(f[3])
                if len(f) > 4:
                    e[1] += int(f[4].split('=')[1])
                    e[2] += int(f[5].split('=')[1])
    return count, edges
