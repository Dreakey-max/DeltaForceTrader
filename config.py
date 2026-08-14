"""全局配置：弹种、费率、阈值、窗口坐标。"""

# ---- 经济参数 ----
FEE_RATE = 0.13          # 实测：手续费 10% + 保证金 3%（不可退）
MIN_GROSS_MARGIN = 0.15  # 盈亏线：1/(1-FEE) - 1 ≈ 15%
TARGET_TAXED_RETURN = 0.05  # 目标税后收益：≥5% 才值得挂单

# ---- 弹种（8 款：4 三级 + 4 四级）----
BULLETS = {
    "45-70 Govt RN":   {"grade": 3, "max_pos": 500,   "max_capital": 300_000},
    "9x39mm PAB-7":    {"grade": 3, "max_pos": 500,   "max_capital": 250_000},
    "7.62x39mm PS":    {"grade": 3, "max_pos": 800,   "max_capital": 500_000},
    "9x39mm SP5":      {"grade": 3, "max_pos": 500,   "max_capital": 300_000},
    "45-70 Govt FMJ":  {"grade": 4, "max_pos": 300,   "max_capital": 400_000},
    "12 Gauge独头 AP-20": {"grade": 4, "max_pos": 500, "max_capital": 300_000},
    ".50 AE FMJ":      {"grade": 4, "max_pos": 300,   "max_capital": 350_000},
    "7.62x39mm BP":    {"grade": 4, "max_pos": 400,   "max_capital": 600_000},
}

# ---- 游戏内名称匹配 ----
# kkrb 全名 -> 搜索词 / 仓库网格简称 / 详情面板校验关键词。
IN_GAME = {
    "45-70 Govt RN": {
        "search": ["45-70", "45-70 RN", "45-70 Govt RN"],
        "grid": ["45-70"],
        "verify": ["RN"],
    },
    "45-70 Govt FMJ": {
        "search": ["45-70", "45-70 FMJ", "45-70 Govt FMJ"],
        "grid": ["45-70"],
        "verify": ["FMJ"],
    },
    "9x39mm PAB-7": {
        "search": ["9x39", "PAB-7", "9x39mm PAB-7"],
        "grid": ["9*39", "9x39", "9 39", "939"],
        "verify": ["PAB-7"],
    },
    "9x39mm SP5": {
        "search": ["9x39", "SP5", "9x39mm SP5"],
        "grid": ["9*39", "9x39", "9 39", "939"],
        "verify": ["SP5"],
    },
    "7.62x39mm PS": {
        "search": ["7.62x39", "7.62x39 PS", "7.62x39mm PS"],
        "grid": ["7.62*39", "7.62x39", "76239", "7.62 39"],
        "verify": ["PS"],
    },
    "7.62x39mm BP": {
        "search": ["7.62x39", "7.62x39 BP", "7.62x39mm BP"],
        "grid": ["7.62*39", "7.62x39", "76239", "7.62 39"],
        "verify": ["BP"],
    },
    "12 Gauge独头 AP-20": {
        "search": ["AP-20", "12 Gauge"],
        "grid": ["独头", "AP-20", "AP20"],
        "verify": ["AP-20"],
    },
    ".50 AE FMJ": {
        "search": [".50 AE", ".50 AE FMJ", ".50 FMJ"],
        "grid": [".50", "50 AE"],
        "verify": ["FMJ"],
    },
}

# ---- 信号参数 ----
BUY_PERCENTILE = 0.25   # 价格低于近 24h 的 P25 才考虑买
SELL_PERCENTILE = 0.80  # 价格高于近 24h 的 P80 才考虑卖
WINDOW_HOURS = 24       # 滚动窗口

# ---- 官方补货时段（社区汇总，待实测校准）----
RESTOCK_WINDOWS = [(0, 2), (5, 6), (17, 19)]  # 凌晨0-2、5-6、17-19

# ---- 数据库 ----
DB_PATH = "prices.db"

# ---- 执行层 ----
WINDOW = (1920, 1080)   # 实测游戏窗口分辨率（2026-08-10 实时截屏确认）
OCR_MODEL_DIR = r"C:\Users\27716\Documents\Codex\2026-08-08\w-y\work\easyocr_models"

# 端游坐标（1917×1078 截图基准，按 WINDOW 等比换算）
COORDS = {
    "nav_trade":    (710 / 1917, 52 / 1078),   # 顶部导航·交易行（2026-08-10 实测）
    "nav_storage":  (323 / 1917, 52 / 1078),   # 顶部导航·仓库
    "tab_buy":      (203 / 1917, 110 / 1078),  # 交易行·购买
    "tab_sell":     (333 / 1917, 109 / 1078),  # 交易行·出售
    "search_box":   (183 / 1917, 172 / 1078),  # 搜索框（文本中心，实测）
    "cat_ammo":     (124 / 1917, 486 / 1078),  # 左侧分类·弹药（100734 实测）
    "detail_price": (318 / 1917, 184 / 1078),  # 待售列表·在售最低价数值
    "buy_qty":      (1700 / 1917, 741 / 1078), # 待售列表·数量滑块右端（拉满=200）
    "buy_confirm":  (0.853, 0.800),            # 待售列表·购买按钮（哈夫币图标+成交价，2026-08-12 新UI实测）
    "ladder_y":     943 / 1078,                # 购买价格档位条 y
    "ladder_x0":    217 / 1917,                # 档位条第一档 x
    "ladder_dx":    153 / 1917,                # 档位间距
    "btn_back":     (161 / 1917, 1053 / 1078), # 待售列表·返回
    "sell_dialog":  (1405 / 1917, 701 / 1078), # 上架弹窗（回收价对比）·上架
    "sell_dialog_back": (975 / 1917, 944 / 1078),  # 上架弹窗·返回
    "sell_price":   (591 / 1917, 339 / 1078),  # 上架面板·在售最低价数值
    "sell_confirm": (0.681, 0.692),             # 上架面板·上架确认（2026-08-12 用户标注校准）
    "sell_ladder_y":  0.670,                    # 上架面板·最低档黄色进度条 y（2026-08-11 实测）
    "sell_ladder_x0": 0.207,                    # 上架面板·最低档 x（2026-08-11 实测）
    "sell_ladder_dx": 128 / 1917,
    "item_sell_btn": (1252 / 1917, 624 / 1078), # 仓库面板·出售（武器布局实测；弹药布局用 OCR）
    "ammo_split_btn": (1391 / 1917, 408 / 1078), # 仓库面板·弹药拆分（100924 实测）
    "ammo_search_rel_btn": (1391 / 1917, 443 / 1078), # 仓库面板·搜索关联
}

# 上架选择「最低档」= 档位条第一项
SELL_LADDER_INDEX = 0

# OCR 扫描阈值
OCR_CONF_MIN = 0.35

# 买入校验：搜索后打开详情，OCR 在售最低价与 kkrb 最新价偏差超过此比例则中止
BUY_PRICE_TOLERANCE = 0.15
