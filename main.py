# -*- coding: utf-8 -*-
"""Консольный интерфейс рекомендательной системы выбора платы ПЛИС.

Примеры:
  python main.py init-db
  python main.py list
  python main.py recommend --type custom --le 20000 --mem 800 --dsp 20 --io 40 --ram 32 --need ethernet --want adc
  python main.py recommend --type noc --topology mesh --nodes 16 --routing xy
  python main.py recommend --config request.json [--json]
  python main.py interactive
  python main.py web
  python main.py add-board board.json
"""
import argparse
import json
import sys

import boards_db
from noc_model import NocError, TOPOLOGIES, ROUTING_SUPPORT, ROUTING_NAMES
from recommender import recommend, format_report, FEATURES


def cmd_list(_):
    rows = boards_db.get_boards()
    hdr = (f"{'Плата':<14}{'ПЛИС':<18}{'LE':>7}{'Мем,Кб':>8}{'DSP':>5}{'PLL':>4}{'I/O':>5}"
           f"{'RAM,МБ':>8} {'HPS':<4}{'Eth':<7}{'Video':<6}")
    print(hdr)
    print("-" * len(hdr))
    for b in rows:
        print(f"{b['name']:<14}{b['fpga_device']:<18}{b['logic_elements']:>7}{b['memory_kbit']:>8}"
              f"{b['mult18']:>5}{b['plls']:>4}{b['user_io']:>5}{b['ext_ram_mb']:>8g} "
              f"{'да' if b['has_hps'] else '-':<4}{b['ethernet']:<7}{b['video']:<6}")
    print(f"\nВсего плат: {len(rows)}")


def cmd_add(args):
    with open(args.file, encoding="utf-8") as f:
        data = json.load(f)
    for b in (data if isinstance(data, list) else [data]):
        boards_db.add_board(b, replace=True)
        print("Добавлена/обновлена плата:", b.get("name"))


def request_from_args(a):
    req = dict(project_type=a.type, logic_elements=a.le, memory_kbit=a.mem, mult18=a.dsp,
               plls=a.plls, user_io=a.io, ext_ram_mb=a.ram, switches=a.switches,
               buttons=a.buttons, leds=a.leds, seg7=a.seg7, need=a.need, want=a.want, vendor=a.vendor)
    if a.type == "noc":
        if not (a.topology and a.nodes and a.routing):
            sys.exit("Для --type noc обязательны --topology, --nodes, --routing")
        req["noc"] = dict(topology=a.topology, nodes=a.nodes, routing=a.routing,
                          flit_width=a.flit_width, buffer_depth=a.buffer_depth, vcs=a.vcs,
                          rows=a.rows, cols=a.cols, pe_le=a.pe_le, pe_mem_kbit=a.pe_mem,
                          pe_mult18=a.pe_dsp, io_required=max(a.io, 4))
    return req


def cmd_recommend(a):
    req = json.load(open(a.config, encoding="utf-8")) if a.config else request_from_args(a)
    try:
        res = recommend(req)
    except (NocError, ValueError, TypeError) as e:
        sys.exit(f"Ошибка во входных данных: {e}")
    if a.json:
        print(json.dumps(res, ensure_ascii=False, indent=2, default=str))
    else:
        print(format_report(res))


def _ask(prompt, cast=str, default=None, choices=None):
    while True:
        s = input(f"{prompt}" + (f" [{default}]" if default is not None else "") + ": ").strip()
        if not s and default is not None:
            return default
        if not s:
            continue
        try:
            v = cast(s)
        except ValueError:
            print("  Неверный формат, повторите.")
            continue
        if choices and v not in choices:
            print(f"  Допустимо: {', '.join(map(str, choices))}")
            continue
        return v


def cmd_interactive(_):
    print("Подбор отладочной платы ПЛИС (Enter - значение по умолчанию)\n")
    t = _ask("Тип проекта: 1 - произвольный, 2 - сеть на кристалле", int, choices=(1, 2))
    req = {"project_type": "custom" if t == 1 else "noc"}
    if t == 2:
        print("Топологии:", ", ".join(TOPOLOGIES))
        topo = _ask("Тип сети", str, choices=list(TOPOLOGIES))
        n = _ask("Количество узлов", int)
        print("Алгоритмы для этой топологии:", ", ".join(ROUTING_SUPPORT[topo]))
        routing = _ask("Алгоритм маршрутизации", str, choices=ROUTING_SUPPORT[topo])
        w = _ask("Разрядность flit, бит", int, 32)
        d = _ask("Глубина буфера, flit", int, 4)
        vcs = _ask("Виртуальных каналов", int, 1)
        pe = _ask("Логика одного узла (PE), LE", int, 0)
        pm = _ask("Память одного узла, Кбит", float, 0)
        pd = _ask("Умножителей 18x18 на узел", int, 0)
        req["noc"] = dict(topology=topo, nodes=n, routing=routing, flit_width=w, buffer_depth=d,
                          vcs=vcs, pe_le=pe, pe_mem_kbit=pm, pe_mult18=pd)
    else:
        req["logic_elements"] = _ask("Логических элементов (LE)", int, 0)
        req["memory_kbit"] = _ask("Встроенной памяти, Кбит", float, 0)
        req["mult18"] = _ask("Умножителей 18x18/DSP", int, 0)
        req["plls"] = _ask("PLL", int, 0)
    req["user_io"] = _ask("Линий ввода-вывода на разъёмах", int, 0)
    req["ext_ram_mb"] = _ask("Внешней памяти, МБ", float, 0)
    req["switches"] = _ask("Переключателей", int, 0)
    req["buttons"] = _ask("Кнопок", int, 0)
    req["leds"] = _ask("Светодиодов", int, 0)
    req["seg7"] = _ask("7-сегментных индикаторов", int, 0)
    print("Возможности:", ", ".join(FEATURES))
    req["need"] = _ask("Обязательные (через запятую)", str, "")
    req["want"] = _ask("Желательные (через запятую)", str, "")
    v = _ask("Производитель ПЛИС (Intel/Xilinx или пусто)", str, "")
    req["vendor"] = v or None
    print()
    try:
        print(format_report(recommend(req)))
    except (NocError, ValueError, TypeError) as e:
        print("Ошибка во входных данных:", e)


def build_parser():
    p = argparse.ArgumentParser(description="Рекомендательная система выбора платы ПЛИС")
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("init-db", help="создать/пересоздать базу плат").set_defaults(
        f=lambda a: (boards_db.init_db(), print("База создана:", boards_db.DB_PATH)))
    sub.add_parser("list", help="список плат в базе").set_defaults(f=cmd_list)
    sub.add_parser("interactive", help="диалоговый режим").set_defaults(f=cmd_interactive)
    sub.add_parser("web", help="веб-интерфейс (http://127.0.0.1:8000)").set_defaults(f=lambda a: __import__("webapp").main())
    ab = sub.add_parser("add-board", help="добавить плату из JSON")
    ab.add_argument("file")
    ab.set_defaults(f=cmd_add)

    r = sub.add_parser("recommend", help="подобрать плату")
    r.add_argument("--config", help="JSON-файл с запросом")
    r.add_argument("--json", action="store_true", help="вывод в JSON")
    r.add_argument("--type", choices=["custom", "noc"], default="custom", help="тип проекта")
    r.add_argument("--le", type=int, default=0, help="логические элементы")
    r.add_argument("--mem", type=float, default=0, help="память, Кбит")
    r.add_argument("--dsp", type=int, default=0, help="умножители 18x18")
    r.add_argument("--plls", type=int, default=0)
    r.add_argument("--io", type=int, default=0, help="линии I/O на разъёмах")
    r.add_argument("--ram", type=float, default=0, help="внешняя память, МБ")
    r.add_argument("--switches", type=int, default=0)
    r.add_argument("--buttons", type=int, default=0)
    r.add_argument("--leds", type=int, default=0)
    r.add_argument("--seg7", type=int, default=0)
    r.add_argument("--need", default="", help=f"обязательные: {','.join(FEATURES)}")
    r.add_argument("--want", default="", help="желательные (те же названия)")
    r.add_argument("--vendor", choices=["Intel", "Xilinx"], default=None)
    g = r.add_argument_group("параметры сети на кристалле (--type noc)")
    g.add_argument("--topology", choices=list(TOPOLOGIES))
    g.add_argument("--nodes", type=int)
    g.add_argument("--routing", help="; ".join(f"{t}: {','.join(v)}" for t, v in ROUTING_SUPPORT.items()))
    g.add_argument("--flit-width", type=int, default=32)
    g.add_argument("--buffer-depth", type=int, default=4)
    g.add_argument("--vcs", type=int, default=1)
    g.add_argument("--rows", type=int)
    g.add_argument("--cols", type=int)
    g.add_argument("--pe-le", type=int, default=0, help="LE на один узел (PE)")
    g.add_argument("--pe-mem", type=float, default=0, help="Кбит памяти на узел")
    g.add_argument("--pe-dsp", type=int, default=0, help="умножителей на узел")
    r.set_defaults(f=cmd_recommend)
    return p


if __name__ == "__main__":
    args = build_parser().parse_args()
    args.f(args)
