# -*- coding: utf-8 -*-
"""Движок рекомендательной системы выбора отладочной платы ПЛИС.

1) Жёсткие требования (ресурсы, интерфейсы, производитель) отсекают платы.
2) Для подходящих плат считается оценка 0..100:
     70 % - "посадка" проекта на кристалл (лучше всего ~65 % нагрузки:
            запас на трассировку, но без перерасхода дорогой платы),
     30 % - выполнение желаемых (необязательных) возможностей.
"""
import math
from noc_model import NocParams, NocError, estimate, reasonable_size
import boards_db

# Допустимая доля использования ресурсов кристалла
LIMITS = {"logic_elements": 0.75, "memory_kbit": 0.90, "mult18": 0.95}
SWEET_SPOT = 0.65
W_FIT, W_WANT = 0.70, 0.30

RESOURCE_TITLES = {
    "logic_elements": "логика, LE", "memory_kbit": "память, Кбит", "mult18": "умножители 18x18",
    "plls": "PLL", "user_io": "линии I/O", "ext_ram_mb": "внешняя память, МБ",
}
NUMERIC_MIN = ["plls", "user_io", "ext_ram_mb", "switches", "buttons", "leds", "seg7"]
FEATURES = {
    "ethernet": ("Ethernet", lambda b: b["ethernet"] != "none"),
    "ethernet1g": ("Ethernet 1 Гбит/с", lambda b: b["ethernet"] == "1G"),
    "video": ("видеовыход", lambda b: b["video"] != "none"),
    "hdmi": ("HDMI", lambda b: b["video"] == "HDMI"),
    "adc": ("АЦП", lambda b: bool(b["adc"])),
    "arduino": ("разъём Arduino", lambda b: bool(b["arduino"])),
    "hps": ("ARM-процессор (HPS)", lambda b: bool(b["has_hps"])),
}


def _need_list(v):
    if not v:
        return []
    if isinstance(v, str):
        v = [x.strip() for x in v.split(",") if x.strip()]
    bad = [x for x in v if x not in FEATURES]
    if bad:
        raise ValueError(f"Неизвестные возможности: {bad}. Доступны: {', '.join(FEATURES)}")
    return list(v)


def normalize_request(req):
    """Приводит запрос пользователя к единому виду."""
    r = dict(req)
    r["need"] = _need_list(r.get("need"))
    r["want"] = _need_list(r.get("want"))
    r["project_type"] = r.get("project_type", "custom")
    return r


def build_requirements(req):
    """Из запроса получает итоговые числовые требования и (для NoC) оценку сети."""
    req = normalize_request(req)
    need = {k: float(req.get(k, 0) or 0) for k in
            ["logic_elements", "memory_kbit", "mult18"] + NUMERIC_MIN}
    noc = None
    if req["project_type"] == "noc":
        p = req.get("noc")
        if not p:
            raise NocError("Для типа проекта 'сеть на кристалле' нужны параметры noc: "
                           "topology, nodes, routing")
        params = NocParams(**p)
        noc = estimate(params)
        for k in ("logic_elements", "memory_kbit", "mult18", "plls"):
            need[k] = max(need[k], noc[k])
        need["user_io"] = max(need["user_io"], noc["user_io"])
    elif req["project_type"] != "custom":
        raise ValueError("project_type должен быть 'custom' или 'noc'")
    return req, need, noc


def evaluate_board(board, need, req):
    """Проверка платы: (подходит?, причины отказа, загрузка ресурсов, pressure)."""
    reasons = []
    if req.get("vendor") and board["vendor"].lower() != req["vendor"].lower():
        reasons.append(f"другой производитель ПЛИС ({board['vendor']})")
    util = {}
    pressure = 0.0
    for key, lim in LIMITS.items():
        avail = board[key]
        u = need[key] / avail if avail else (0 if need[key] == 0 else float("inf"))
        util[key] = u
        pressure = max(pressure, u / lim)
        if u > lim:
            if u > 1:
                reasons.append(f"не хватает ресурса «{RESOURCE_TITLES[key]}»: нужно {need[key]:.0f}, есть {avail}")
            else:
                reasons.append(f"«{RESOURCE_TITLES[key]}»: загрузка {u:.0%} выше допустимых {lim:.0%} "
                               f"(риск не сойтись по трассировке)")
    for key in NUMERIC_MIN:
        if need[key] > board[key]:
            reasons.append(f"не хватает «{RESOURCE_TITLES.get(key, key)}»: нужно {need[key]:g}, есть {board[key]:g}")
    for f in req["need"]:
        if not FEATURES[f][1](board):
            reasons.append(f"нет обязательной возможности: {FEATURES[f][0]}")
    return not reasons, reasons, util, pressure


def fit_score(pressure):
    if pressure <= SWEET_SPOT:
        return pressure / SWEET_SPOT
    return max(0.0, 1.0 - (pressure - SWEET_SPOT) / (1.0 - SWEET_SPOT) * 0.4)


def max_nodes(board, noc_params, need_other, limit=2048):
    """Наибольшее число узлов выбранной NoC, помещающееся на плату."""
    best = 0
    d = dict(noc_params)
    for n in range(2, limit + 1):
        if not reasonable_size(d["topology"], n):
            continue
        d["nodes"] = n
        d.pop("rows", None)
        d.pop("cols", None)
        try:
            e = estimate(NocParams(**d))
        except NocError:
            continue
        ok = (e["logic_elements"] <= board["logic_elements"] * LIMITS["logic_elements"]
              and e["memory_kbit"] <= board["memory_kbit"] * LIMITS["memory_kbit"]
              and e["mult18"] <= board["mult18"] * LIMITS["mult18"])
        if ok:
            best = n
        elif e["logic_elements"] > board["logic_elements"] * 3:
            break
    return best


def recommend(req, db_path=boards_db.DB_PATH):
    req, need, noc = build_requirements(req)
    boards = boards_db.get_boards(db_path)
    ranking, rejected = [], []
    for b in boards:
        ok, reasons, util, pressure = evaluate_board(b, need, req)
        if not ok:
            rejected.append(dict(board=b["name"], reasons=reasons, util=util))
            continue
        wants = req["want"]
        got = [w for w in wants if FEATURES[w][1](b)]
        want_score = len(got) / len(wants) if wants else 1.0
        score = 100 * (W_FIT * fit_score(pressure) + W_WANT * want_score)
        ranking.append(dict(board=b["name"], score=round(score, 1), util=util, pressure=pressure,
                            wants_met=got, wants_missed=[w for w in wants if w not in got], data=b))
    ranking.sort(key=lambda x: (-x["score"], x["data"]["logic_elements"]))
    result = dict(request=req, requirements=need, noc=noc, ranking=ranking, rejected=rejected)
    if noc:
        p = dict(req["noc"])
        result["capacity"] = {b["name"]: max_nodes(b, p, need) for b in boards}
    return result


# --------------------------- текстовый отчёт ---------------------------
def format_report(res):
    out = []
    req, need, noc = res["request"], res["requirements"], res["noc"]
    out.append("☺︎ " * 19)
    out.append("РЕКОМЕНДАЦИЯ ОТЛАДОЧНОЙ ПЛАТЫ ПЛИС")
    out.append("☺︎ " * 19)
    if noc:
        i = noc["info"]
        out.append("Тип проекта: сеть на кристалле")
        out.append(f"  Топология: {i['topology']} ({i['description']}), узлов: {i['nodes']}, "
                   f"маршрутизаторов: {i['routers']}, линков: {i['links']}")
        out.append(f"  Маршрутизация: {i['routing']}; flit {i['flit_width']} бит, "
                   f"буфер {i['buffer_depth']} flit, виртуальных каналов: {i['vcs']}")
        b = noc["breakdown"]
        out.append(f"  Оценка логики: маршрутизаторы {b['routers_le']} + интерфейсы узлов {b['ni_le']} "
                   f"+ PE {b['pe_le']} + служебная {b['infra_le']} LE (+5 % glue)")
        for w in noc["warnings"]:
            out.append(f"  ! {w}")
    else:
        out.append("Тип проекта: произвольный")
    out.append("Итоговые требования: " + ", ".join(
        f"{RESOURCE_TITLES[k]}: {need[k]:g}" for k in RESOURCE_TITLES if need.get(k)))
    extra = [f"{k}>={need[k]:g}" for k in ("switches", "buttons", "leds", "seg7") if need.get(k)]
    if extra:
        out.append("Периферия: " + ", ".join(extra))
    if req["need"]:
        out.append("Обязательно: " + ", ".join(FEATURES[f][0] for f in req["need"]))
    if req["want"]:
        out.append("Желательно: " + ", ".join(FEATURES[f][0] for f in req["want"]))
    if req.get("vendor"):
        out.append(f"Ограничение по производителю: {req['vendor']}")
    out.append("")

    rank = res["ranking"]
    if rank:
        best = rank[0]
        out.append(f"★ РЕКОМЕНДУЕМАЯ ПЛАТА: {best['board']}  (оценка {best['score']}/100)")
        d = best["data"]
        out.append(f"  ПЛИС {d['fpga_device']} ({d['family']}), САПР: {d['toolchain']}")
        out.append("  Загрузка: " + "; ".join(
            f"{RESOURCE_TITLES[k]} {best['util'][k]:.0%}" for k in LIMITS))
        if best["pressure"] > 0.9:
            out.append("  ! Загрузка близка к допустимой: возможны проблемы с трассировкой и частотой.")
        if best["wants_missed"]:
            out.append("  ! Нет желаемого: " + ", ".join(FEATURES[w][0] for w in best["wants_missed"]))
        if d["notes"]:
            out.append(f"  Примечание: {d['notes']}")
        out.append("")
        out.append("Все подходящие платы (по убыванию оценки):")
        hdr = f"{'#':<3}{'Плата':<15}{'Оценка':>7}{'LE':>6}{'Память':>8}{'DSP':>6}  Желаемое"
        out.append(hdr)
        out.append("-" * len(hdr) + "-" * 14)
        for n, r in enumerate(rank, 1):
            u = r["util"]
            wm = ("есть всё" if not r["wants_missed"] else "нет: " + ",".join(r["wants_missed"])) \
                if req["want"] else "-"
            out.append(f"{n:<3}{r['board']:<15}{r['score']:>7}{u['logic_elements']:>6.0%}"
                       f"{u['memory_kbit']:>8.0%}{u['mult18']:>6.0%}  {wm}")
    else:
        out.append("✗ НИ ОДНА ПЛАТА ЛАБОРАТОРИИ НЕ ПОДХОДИТ ПОД ЗАДАННЫЕ ТРЕБОВАНИЯ.")
        out.append("  Ближе всего (меньше всего нарушений):")
        for r in sorted(res["rejected"], key=lambda r: len(r["reasons"]))[:3]:
            out.append(f"   - {r['board']}: " + "; ".join(r["reasons"]))
        if noc:
            out.append("  Совет: уменьшите число узлов/разрядность flit/глубину буфера, "
                       "выберите более простую маршрутизацию либо разбейте сеть на несколько плат.")
    if res["rejected"] and rank:
        out.append("")
        out.append("Отклонённые платы:")
        for r in res["rejected"]:
            out.append(f"  ✗ {r['board']}: " + "; ".join(r["reasons"]))
    if "capacity" in res:
        out.append("")
        out.append("Максимальное число узлов этой NoC (топология/маршрутизация/параметры те же) на каждой плате:")
        out.append("  " + ", ".join(f"{k}: {v}" for k, v in sorted(res["capacity"].items(), key=lambda x: -x[1])))
    out.append("")
    out.append("Оценка ресурсов NoC приблизительна (±30 %); перед выбором платы проверьте синтезом.")
    return "\n".join(out)
