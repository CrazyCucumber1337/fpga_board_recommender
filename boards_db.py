# -*- coding: utf-8 -*-
"""База данных отладочных плат ПЛИС лаборатории САПР (SQLite).

Источник списка плат: https://miem.hse.ru/edu/ce/cadsystem/fpga_dev_boards1 + DE0-CV.
Параметры, которых нет на странице лаборатории (число умножителей, объём
внешней памяти, число линий ввода-вывода на разъёмах и т.п.), внесены по
документации производителей (Terasic / Intel / Digilent / AMD-Xilinx).
Поле data_source показывает, откуда взяты данные; значения с пометкой
"проверить" желательно сверить с руководством на конкретную плату.
"""
import os
import sqlite3

DB_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "boards.db")

# (имя столбца, тип SQL, описание)
COLUMNS = [
    ("name", "TEXT UNIQUE NOT NULL", "Название платы"),
    ("vendor", "TEXT NOT NULL", "Производитель ПЛИС: Intel / Xilinx"),
    ("fpga_device", "TEXT NOT NULL", "Микросхема ПЛИС"),
    ("family", "TEXT NOT NULL", "Семейство"),
    ("toolchain", "TEXT NOT NULL", "САПР"),
    ("logic_elements", "INTEGER NOT NULL", "Логические элементы (LE / Logic Cells)"),
    ("memory_kbit", "INTEGER NOT NULL", "Встроенная память, Кбит"),
    ("mult18", "INTEGER NOT NULL", "Аппаратные умножители 18x18 (DSP)"),
    ("plls", "INTEGER NOT NULL", "PLL / CMT"),
    ("user_io", "INTEGER NOT NULL", "Пользовательские линии I/O на разъёмах расширения"),
    ("ext_ram_mb", "REAL NOT NULL", "Внешняя память, доступная из ПЛИС, МБ (SDRAM/DDR/SRAM)"),
    ("has_hps", "INTEGER NOT NULL", "Есть ARM-процессор (HPS)"),
    ("hps_ddr_mb", "INTEGER NOT NULL", "DDR3 процессорной части, МБ"),
    ("ethernet", "TEXT NOT NULL", "none / 10/100 / 1G"),
    ("video", "TEXT NOT NULL", "none / VGA / HDMI"),
    ("adc", "INTEGER NOT NULL", "АЦП"),
    ("arduino", "INTEGER NOT NULL", "Разъём Arduino"),
    ("switches", "INTEGER NOT NULL", "Переключатели"),
    ("buttons", "INTEGER NOT NULL", "Кнопки"),
    ("leds", "INTEGER NOT NULL", "Светодиоды"),
    ("seg7", "INTEGER NOT NULL", "7-сегментных индикаторов"),
    ("flash_kbit", "INTEGER NOT NULL", "Пользовательская flash в кристалле, Кбит"),
    ("data_source", "TEXT NOT NULL", "Источник данных"),
    ("notes", "TEXT", "Примечания"),
]
COLUMN_NAMES = [c[0] for c in COLUMNS]

SRC_PAGE = "страница лаборатории + документация производителя"
SRC_CHECK = "страница лаборатории + документация (часть значений - проверить)"

BOARDS = [
    dict(name="DE1-SoC", vendor="Intel", fpga_device="5CSEMA5F31C6", family="Cyclone V SoC",
         toolchain="Quartus Prime", logic_elements=85000, memory_kbit=4450, mult18=174, plls=6,
         user_io=72, ext_ram_mb=64, has_hps=1, hps_ddr_mb=1024, ethernet="1G", video="VGA",
         adc=1, arduino=0, switches=10, buttons=4, leds=10, seg7=6, flash_kbit=0,
         data_source=SRC_PAGE, notes="Двухъядерный ARM Cortex-A9; 2 разъёма GPIO 2x20"),
    dict(name="DE10-Nano", vendor="Intel", fpga_device="5CSEBA6U23I7", family="Cyclone V SoC",
         toolchain="Quartus Prime", logic_elements=110000, memory_kbit=5570, mult18=224, plls=6,
         user_io=88, ext_ram_mb=0, has_hps=1, hps_ddr_mb=1024, ethernet="1G", video="HDMI",
         adc=1, arduino=1, switches=4, buttons=2, leds=8, seg7=0, flash_kbit=0,
         data_source=SRC_PAGE, notes="Внешней памяти на стороне ПЛИС нет; 2 GPIO 2x20 + Arduino"),
    dict(name="DE10-Lite", vendor="Intel", fpga_device="10M50DAF484C7G", family="MAX 10",
         toolchain="Quartus Prime", logic_elements=50000, memory_kbit=1638, mult18=144, plls=4,
         user_io=52, ext_ram_mb=64, has_hps=0, hps_ddr_mb=0, ethernet="none", video="VGA",
         adc=1, arduino=1, switches=10, buttons=2, leds=10, seg7=6, flash_kbit=0,
         data_source=SRC_PAGE, notes="SDRAM 64 МБ, акселерометр"),
    dict(name="DE10-Standard", vendor="Intel", fpga_device="5CSXFC6D6F31C6N", family="Cyclone V SoC",
         toolchain="Quartus Prime", logic_elements=110000, memory_kbit=5761, mult18=224, plls=6,
         user_io=72, ext_ram_mb=64, has_hps=1, hps_ddr_mb=1024, ethernet="1G", video="VGA",
         adc=1, arduino=0, switches=10, buttons=4, leds=10, seg7=6, flash_kbit=0,
         data_source=SRC_PAGE, notes="41509 ALM; HPS: двухъядерный Cortex-A9"),
    dict(name="DE0-Nano", vendor="Intel", fpga_device="EP4CE22F17C6N", family="Cyclone IV E",
         toolchain="Quartus Prime", logic_elements=22320, memory_kbit=594, mult18=66, plls=4,
         user_io=85, ext_ram_mb=32, has_hps=0, hps_ddr_mb=0, ethernet="none", video="none",
         adc=1, arduino=0, switches=4, buttons=2, leds=8, seg7=0, flash_kbit=0,
         data_source=SRC_PAGE, notes="На странице: макс. 153 вывода ввода-вывода кристалла; на разъёмах ~85"),
    dict(name="MAX 10 Plus", vendor="Intel", fpga_device="10M50DAF484C6G", family="MAX 10",
         toolchain="Quartus Prime", logic_elements=50000, memory_kbit=1638, mult18=144, plls=4,
         user_io=52, ext_ram_mb=0, has_hps=0, hps_ddr_mb=0, ethernet="none", video="none",
         adc=1, arduino=0, switches=10, buttons=5, leds=10, seg7=2, flash_kbit=5888,
         data_source=SRC_CHECK,
         notes="user_io, ext_ram_mb, video, ethernet на странице не указаны - проверить по руководству платы"),
    dict(name="Nexys4 DDR", vendor="Xilinx", fpga_device="XC7A100T-1CSG324C", family="Artix-7",
         toolchain="Vivado", logic_elements=101440, memory_kbit=4860, mult18=240, plls=6,
         user_io=40, ext_ram_mb=128, has_hps=0, hps_ddr_mb=0, ethernet="10/100", video="VGA",
         adc=1, arduino=0, switches=16, buttons=5, leds=16, seg7=8, flash_kbit=0,
         data_source=SRC_PAGE, notes="DDR2 128 МБ, 5 портов Pmod, USB-HID, акселерометр, микрофон"),
    dict(name="Cmod A7-35T", vendor="Xilinx", fpga_device="XC7A35T-1CPG236C", family="Artix-7",
         toolchain="Vivado", logic_elements=33280, memory_kbit=1800, mult18=90, plls=5,
         user_io=52, ext_ram_mb=0.5, has_hps=0, hps_ddr_mb=0, ethernet="none", video="none",
         adc=1, arduino=0, switches=0, buttons=2, leds=2, seg7=0, flash_kbit=0,
         data_source=SRC_PAGE, notes="SRAM 512 КБ, 44 цифровых I/O на DIP-48 + Pmod, мало периферии"),
    dict(name="Basys 3", vendor="Xilinx", fpga_device="XC7A35T-1CPG236C", family="Artix-7",
         toolchain="Vivado", logic_elements=33280, memory_kbit=1800, mult18=90, plls=5,
         user_io=32, ext_ram_mb=0, has_hps=0, hps_ddr_mb=0, ethernet="none", video="VGA",
         adc=1, arduino=0, switches=16, buttons=5, leds=16, seg7=4, flash_kbit=0,
         data_source=SRC_PAGE, notes="4 порта Pmod (один XADC), USB-HID"),
    dict(name="DE0-CV", vendor="Intel", fpga_device="5CEBA4F23C7N", family="Cyclone V E",
         toolchain="Quartus Prime", logic_elements=49000, memory_kbit=3080, mult18=132, plls=4,
         user_io=72, ext_ram_mb=64, has_hps=0, hps_ddr_mb=0, ethernet="none", video="VGA",
         adc=0, arduino=0, switches=10, buttons=4, leds=10, seg7=6, flash_kbit=0,
         data_source="документация производителя (в списке лаборатории нет - добавлена по заданию)",
         notes="SDRAM 64 МБ, microSD, PS/2; данные не со страницы лаборатории - проверить"),
]


def connect(path=DB_PATH):
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    return conn


def init_db(path=DB_PATH, reset=True):
    """Создаёт таблицу и заполняет её платами лаборатории."""
    conn = connect(path)
    if reset:
        conn.execute("DROP TABLE IF EXISTS boards")
    cols = ",\n  ".join(f"{n} {t}" for n, t, _ in COLUMNS)
    conn.execute(f"CREATE TABLE IF NOT EXISTS boards (\n  id INTEGER PRIMARY KEY AUTOINCREMENT,\n  {cols}\n)")
    for b in BOARDS:
        add_board(b, conn=conn, replace=True)
    conn.commit()
    conn.close()


def add_board(board, conn=None, replace=False):
    """Добавляет (или заменяет) плату. board - словарь с ключами COLUMN_NAMES."""
    own = conn is None
    if own:
        conn = connect()
    data = {k: board.get(k, None) for k in COLUMN_NAMES}
    for k, v in data.items():
        if v is None and k != "notes":
            raise ValueError(f"Не задано поле '{k}'")
    verb = "INSERT OR REPLACE" if replace else "INSERT"
    q = f"{verb} INTO boards ({','.join(COLUMN_NAMES)}) VALUES ({','.join('?' * len(COLUMN_NAMES))})"
    conn.execute(q, [data[k] for k in COLUMN_NAMES])
    if own:
        conn.commit()
        conn.close()


def get_boards(path=DB_PATH):
    if not os.path.exists(path):
        init_db(path)
    conn = connect(path)
    rows = [dict(r) for r in conn.execute("SELECT * FROM boards ORDER BY logic_elements, name")]
    conn.close()
    return rows


if __name__ == "__main__":
    init_db()
    print(f"База создана: {DB_PATH} ({len(BOARDS)} плат)")
