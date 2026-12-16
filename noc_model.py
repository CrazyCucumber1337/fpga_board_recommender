# -*- coding: utf-8 -*-
"""Оценка аппаратных ресурсов сети на кристалле (NoC) по её параметрам.

Модель аналитическая и грубая (точность порядка +-30 %): типовой
wormhole-маршрутизатор с входной буферизацией, crossbar, арбитром и
сетевым интерфейсом (NI) у каждого узла. Коэффициенты собраны в словарях
ниже и могут быть откалиброваны по результатам реального синтеза.
Единица логики - LE (логический элемент Intel ~ Logic Cell Xilinx).
"""
import math
from collections import Counter
from dataclasses import dataclass
from typing import Optional


class NocError(ValueError):
    pass


TOPOLOGIES = {
    "mesh": "2D-решётка (mesh)",
    "torus": "2D-тор (torus)",
    "ring": "кольцо (ring)",
    "spidergon": "Spidergon",
    "star": "звезда (star)",
    "tree": "бинарное дерево (tree)",
    "hypercube": "гиперкуб (hypercube)",
}

# Алгоритмы маршрутизации, допустимые для топологии
ROUTING_SUPPORT = {
    "mesh": ["xy", "yx", "west_first", "north_last", "negative_first", "odd_even", "adaptive", "table", "source"],
    "torus": ["xy", "yx", "adaptive", "table", "source"],
    "ring": ["shortest", "clockwise", "table", "source"],
    "spidergon": ["across_first", "table", "source"],
    "star": ["direct", "table"],
    "tree": ["up_down", "table", "source"],
    "hypercube": ["ecube", "table", "source"],
}

ROUTING_NAMES = {
    "xy": "XY (dimension-order)", "yx": "YX (dimension-order)",
    "west_first": "West-first (turn model)", "north_last": "North-last (turn model)",
    "negative_first": "Negative-first (turn model)", "odd_even": "Odd-even (turn model)",
    "adaptive": "Адаптивная минимальная (Duato)", "table": "Табличная",
    "source": "Маршрутизация от источника", "shortest": "Кратчайший путь по кольцу",
    "clockwise": "По часовой стрелке", "across_first": "Across-first",
    "direct": "Прямая (через центральный коммутатор)", "up_down": "Up*/Down*",
    "ecube": "E-cube",
}

# Логика маршрутизации на один входной порт, LE
ROUTING_LOGIC = {
    "xy": 25, "yx": 25, "west_first": 45, "north_last": 45, "negative_first": 45,
    "odd_even": 70, "adaptive": 120, "table": 35, "source": 20, "shortest": 22,
    "clockwise": 15, "across_first": 30, "direct": 15, "up_down": 25, "ecube": 25,
}

FIFO_LOGIC_MAX_BITS = 1024   # FIFO больше этого размера кладётся в блочную память
RAM_GRANULE_KBIT = 9         # минимальный блок памяти (M9K ~ M10K ~ половина BRAM18)
INFRA_LE = 300               # служебная логика верхнего уровня (сброс, UART, индикация)


@dataclass
class NocParams:
    topology: str
    nodes: int
    routing: str
    flit_width: int = 32
    buffer_depth: int = 4
    vcs: int = 1
    rows: Optional[int] = None
    cols: Optional[int] = None
    pe_le: int = 0              # ресурсы вычислительного узла (PE) на каждый узел
    pe_mem_kbit: float = 0
    pe_mult18: int = 0
    io_required: int = 4        # линии ввода-вывода (тактовый сигнал, сброс, UART)


def required_vcs(topology, routing):
    """Минимум виртуальных каналов для отсутствия deadlock."""
    if topology in ("torus", "ring") and routing in ("xy", "yx", "shortest", "clockwise"):
        return 2   # dateline
    if topology == "torus" and routing == "adaptive":
        return 3
    if topology == "mesh" and routing == "adaptive":
        return 2
    return 1


def _grid(n, rows, cols, warnings):
    if rows or cols:
        if rows and cols:
            if rows * cols != n:
                raise NocError(f"rows*cols = {rows * cols} не равно числу узлов {n}")
            return rows, cols
        r = rows or cols
        if n % r:
            raise NocError(f"{n} узлов нельзя разложить на сетку со стороной {r}")
        return (r, n // r) if rows else (n // r, r)
    r = 1
    for i in range(1, math.isqrt(n) + 1):
        if n % i == 0:
            r = i
    c = n // r
    if n > 3 and max(r, c) / min(r, c) > 4:
        warnings.append(f"{n} узлов дают вытянутую сетку {r}x{c}; лучше выбрать число узлов, "
                        f"близкое к квадрату, или задать rows/cols")
    return r, c


def build_topology(topo, n, rows=None, cols=None, warnings=None):
    """Возвращает (список числа портов каждого маршрутизатора, число линков, описание)."""
    warnings = warnings if warnings is not None else []
    if topo not in TOPOLOGIES:
        raise NocError(f"Неизвестная топология '{topo}'. Доступны: {', '.join(TOPOLOGIES)}")
    if n < 2:
        raise NocError("Число узлов должно быть не меньше 2")
    ports, links, desc = [], 0, ""
    if topo == "mesh":
        R, C = _grid(n, rows, cols, warnings)
        desc = f"сетка {R}x{C}"
        for r in range(R):
            for c in range(C):
                ports.append((r > 0) + (r < R - 1) + (c > 0) + (c < C - 1) + 1)
        links = R * (C - 1) + C * (R - 1)
    elif topo == "torus":
        R, C = _grid(n, rows, cols, warnings)
        desc = f"тор {R}x{C}"
        if min(R, C) < 2:
            raise NocError("Для тора нужна сетка минимум 2x2; задайте другое число узлов")
        tot = 0
        for r in range(R):
            for c in range(C):
                nb = {((r - 1) % R, c), ((r + 1) % R, c), (r, (c - 1) % C), (r, (c + 1) % C)} - {(r, c)}
                ports.append(len(nb) + 1)
                tot += len(nb)
        links = tot // 2
    elif topo == "ring":
        nb = 1 if n == 2 else 2
        ports = [nb + 1] * n
        links = 1 if n == 2 else n
        desc = f"кольцо из {n} узлов"
    elif topo == "spidergon":
        if n < 4 or n % 2:
            raise NocError("Spidergon требует чётного числа узлов >= 4")
        ports = [4] * n
        links = n + n // 2
        desc = f"Spidergon из {n} узлов"
    elif topo == "star":
        ports = [n]
        links = n
        desc = f"центральный коммутатор на {n} портов"
    elif topo == "tree":
        desc = "бинарное дерево, узлы на листьях (по 2 на маршрутизатор)"
        cur = math.ceil(n / 2)
        links = n
        for i in range(cur):
            k = 2 if i < n // 2 else n % 2
            ports.append(k + (1 if cur > 1 else 0))
        while cur > 1:
            par = math.ceil(cur / 2)
            for j in range(par):
                ch = 2 if j < cur // 2 else cur % 2
                ports.append(ch + (1 if par > 1 else 0))
            links += cur
            cur = par
    elif topo == "hypercube":
        d = max(1, math.ceil(math.log2(n)))
        desc = f"гиперкуб размерности {d}"
        tot = 0
        for i in range(n):
            nb = sum(1 for k in range(d) if (i ^ (1 << k)) < n)
            ports.append(nb + 1)
            tot += nb
        links = tot // 2
        if n & (n - 1):
            warnings.append(f"{n} - не степень двойки: гиперкуб неполный (размерность {d})")
    return ports, links, desc


def router_cost(p, w, depth, vc, algo, n_nodes):
    """Ресурсы одного маршрутизатора с p портами: (LE, Кбит памяти)."""
    le, mem = 0.0, 0.0
    bits = w * depth
    n_fifo = p * vc
    if bits <= FIFO_LOGIC_MAX_BITS:
        le += n_fifo * (bits / 16 + 12)
    else:
        le += n_fifo * 15
        mem += n_fifo * math.ceil(bits / (RAM_GRANULE_KBIT * 1024)) * RAM_GRANULE_KBIT
    le += w * p * max(1, math.ceil((p - 1) / 3))      # crossbar
    le += p * (8 + 3 * p)                              # арбитр выходов
    if vc > 1:
        le += p * vc * (12 + 4 * p)                    # распределитель виртуальных каналов
    le += p * ROUTING_LOGIC[algo]                      # логика маршрутизации
    if algo == "table":
        tbits = n_nodes * max(1, math.ceil(math.log2(max(p, 2))))
        if tbits <= 2048:
            le += tbits / 16
        else:
            mem += math.ceil(tbits / (RAM_GRANULE_KBIT * 1024)) * RAM_GRANULE_KBIT
    le += p * (w + 25)                                 # выходные регистры, flow control
    return le, mem


def estimate(params: NocParams):
    """Оценка ресурсов NoC. Возвращает словарь с требованиями и пояснениями."""
    warnings = []
    topo, algo = params.topology, params.routing
    if topo not in TOPOLOGIES:
        raise NocError(f"Неизвестная топология '{topo}'. Доступны: {', '.join(TOPOLOGIES)}")
    if algo not in ROUTING_SUPPORT[topo]:
        raise NocError(f"Алгоритм '{algo}' не применим к топологии '{topo}'. "
                       f"Допустимые: {', '.join(ROUTING_SUPPORT[topo])}")
    if params.flit_width < 1 or params.buffer_depth < 1 or params.vcs < 1:
        raise NocError("flit_width, buffer_depth и vcs должны быть положительными")
    vc_min = required_vcs(topo, algo)
    vcs = params.vcs
    if vcs < vc_min:
        warnings.append(f"Для {topo}/{algo} без deadlock нужно >= {vc_min} виртуальных каналов; "
                        f"число VC увеличено с {vcs} до {vc_min}")
        vcs = vc_min
    ports, links, desc = build_topology(topo, params.nodes, params.rows, params.cols, warnings)

    le = mem = 0.0
    for p, cnt in Counter(ports).items():
        r_le, r_mem = router_cost(p, params.flit_width, params.buffer_depth, vcs, algo, params.nodes)
        le += cnt * r_le
        mem += cnt * r_mem
    routers_le, routers_mem = le, mem
    ni_le = params.nodes * (2 * params.flit_width + 80)
    pe_le = params.nodes * params.pe_le
    total_le = (routers_le + ni_le + pe_le + INFRA_LE) * 1.05   # +5 % на glue-логику
    total_mem = routers_mem + params.nodes * params.pe_mem_kbit
    total_mult = params.nodes * params.pe_mult18
    return dict(
        logic_elements=math.ceil(total_le), memory_kbit=math.ceil(total_mem),
        mult18=int(total_mult), plls=1, user_io=params.io_required,
        info=dict(topology=TOPOLOGIES[topo], routing=ROUTING_NAMES[algo], description=desc,
                  nodes=params.nodes, routers=len(ports), links=links, max_ports=max(ports),
                  vcs=vcs, flit_width=params.flit_width, buffer_depth=params.buffer_depth),
        breakdown=dict(routers_le=math.ceil(routers_le), ni_le=ni_le, pe_le=pe_le,
                       infra_le=INFRA_LE, routers_mem_kbit=math.ceil(routers_mem)),
        warnings=warnings,
    )


def reasonable_size(topo, n):
    """Допустимо ли n для топологии и даёт ли оно не вырожденную сетку."""
    if topo == "spidergon":
        return n >= 4 and n % 2 == 0
    if topo in ("mesh", "torus"):
        if n < 4:
            return False
        r = 1
        for i in range(1, math.isqrt(n) + 1):
            if n % i == 0:
                r = i
        return n // r / r <= 4
    return n >= 2
