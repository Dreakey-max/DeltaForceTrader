# df_trader — 三角洲行动子弹倒卖自动化

> **三角洲交易助手**：融合 DeltaForceMarketBot（MarketBot）的交易助手；端游（PC 客户端）交易行子弹低买高卖工具：数据采集 → 信号 → 风控 → 执行。

## 结构

```
df_trader/
├── config.py               # 弹种、费率、阈值、坐标、游戏内名称映射
├── data_source.py          # kkrb.net 接口客户端（会话 + CSRF）
├── db.py                   # SQLite 价格库
├── collector.py            # 定时采集 → 入库
├── signals.py              # 滚动分位数信号、买卖窗口、盈亏线
├── risk.py                 # 仓位/止损/冷却控制
├── calibrate.py            # 屏幕校准：截图 + OCR 全部文字坐标
├── execution/
│   ├── ocr.py              # easyocr 价格识别（区域裁剪）
│   ├── detect.py           # 屏幕元素检测（dryrun 与状态机共用）
│   ├── input_ctrl.py       # 模拟输入（随机化 + dryrun 开关）
│   ├── buy_bot.py          # 买入状态机（交易行→弹药→搜索→校验→购买）
│   └── sell_bot.py         # 卖出状态机（仓库→出售→上架弹窗→最低档→确认）
├── marketbot/              # 融合 DeltaForceMarketBot（核心逻辑原样保留）
│   ├── utils.py            # 屏幕坐标换算 / 鼠标操作（与上游一致）
│   ├── BuyBot.py           # 价格识别 + 购买/刷新（与上游一致）
│   └── worker.py           # F8/F9 热键 + 循环线程（QThread→threading）
├── main.py                 # CLI：collect / signals / report / dryrun
└── requirements.txt
```

## 命令

```bash
python main.py collect                     # 拉取一次数据入库
python main.py collect --loop --interval 3600   # 每小时循环采集
python main.py signals                      # 计算买卖信号（默认 24h 窗口）
python main.py signals --window 168         # 7 天窗口
python main.py report --window 168          # 输出可读报告
python main.py dryrun                       # 实时截图 + OCR，只读不点击
python main.py dryrun --img xxx.png         # 离线截图验证识别
python main.py run --plan --window 24       # 只输出买卖决策（信号+风控）
python main.py run --mode dry --side buy    # 游戏内演练：走流程但不点击
python main.py run --mode live --loop --interval 3600  # 真实自动交易（风险自负）
python main.py run --mode live --until detail --item "7.62x39mm PS" --side buy  # 真实点击演练，停在购买前
python calibrate.py                         # 截图 + OCR 保存 calib.txt / calib_screen.png
```

批处理：`start_collector.bat`（循环采集）、`collect_once.bat`（采集+7天信号）、`dryrun.bat`（只读干跑）、`calibrate.bat`（校准截图）、`rehearse.bat`（dry 全流程演练）、`live_test.bat`（真实点击演练，停在确认前）。

## UI 界面（2026-08-13 新增）

`pythonw main_ui.py`（桌面快捷方式「三角洲交易助手」已创建）：
- 弹种下拉选择，显示 kkrb 当前价
- 目标数量输入：留空或 ≥库存 = 全部售出；买入默认 200 发
- 买入/卖出时间输入框（HH:MM），框下自动显示 kkrb 近 7 日建议时段（最低价/最高价时段）
- 「确定」按计划时间调度 BuyBot/SellBot 真实执行；时间已过则顺延到次日；日志实时显示

## UI 界面（2026-08-14 融合 DeltaForceMarketBot）

`main_ui.py` 重做为**双页签深色界面**（`启动交易助手.bat` 或桌面快捷方式启动）：

- 「定时买卖」页签：原有弹种/行情/买卖调度功能不变（提前 5 分钟自动启动游戏进大厅）。
- 「市场抢购」页签：融合 MarketBot 的循环抢购，深色分组布局替代原版拥挤的默认窗口。

MarketBot 核心逻辑（`marketbot/`）与上游仓库逐行一致，只把 PyQt 线程/热键换成
Python threading（无需安装 PyQt5）。F8/F9 热键与界面按钮均可控制。

### 市场抢购使用

1. 进游戏商店页面，把鼠标移到要抢购的物品上（不要点击）；
2. 「市场抢购」页签填好理想价格 / 最高价格 / 循环间隔（毫秒，推荐 150）；
3. 按 F8（或点「开始循环」）记录位置并开始；按 F9（或点「停止循环」）停止。

模式说明：

- 正常模式：底价 > 最高价 → 免费刷新；底价 > 理想价 → 买 31 发刷新；
  底价 ≤ 理想价 → 买 200 发；
- 钥匙卡模式：底价 > 理想价 → 免费刷新；底价 ≤ 理想价 → 买 1 次，
  达到「购买数量」后自动停止（此模式下「最高价格」自动禁用）；
- 哈夫币余额模式：用哈夫币余额差值估算实际成交价（价格柱被隐藏时使用）。

首次启动抢购会加载 easyocr 英文模型（约 10~30 秒），期间界面提示「正在初始化识别引擎」。

## 关键参数（config.py）

- 费率：手续费 10% + 保证金 3% = **13%**（实测：200×564 → 到账 98,016）
- 盈亏线：挂单价须比买入价高 **>15%**（1/0.87）
- 弹种：45-70 Govt RN / FMJ、9x39mm PAB-7 / SP5、7.62x39mm PS / BP、12 Gauge独头 AP-20、.50 AE FMJ
- `IN_GAME`：kkrb 全名 → 游戏内搜索词 / 仓库网格简称 / 详情校验词
- 买入校验：打开详情后 OCR「在售最低价」，与 kkrb 最新价偏差 >15% 中止（防搜错买错）

## 坐标基准

- 窗口分辨率固定 **1917×1078**（2026-08-10 全屏截图 OCR 实测），`config.WINDOW` 统一换算
- 关键界面坐标已验证：大厅导航、交易行搜索框/弹药分类、待售列表（在售最低价/兑换/档位条）、上架弹窗（军需处回收价）、上架面板（档位条/上架确认）
- 仓库右侧面板按钮位置随物品类型变化（弹药 拆分@1391,408；武器 出售@1252,624），卖出用 OCR 定位 + 固定坐标兜底
- 上架物品面板（2026-08-13 新版实测）：数量文字 X/Y @ (0.634,0.484)；数量滑块轨道 x 0.605~0.756, y≈0.516（减号 0.581,0.516 / 加号 0.785,0.516，每点 ±1）；价格滑块轨道 x 0.604~0.763, y≈0.596（减号 0.589,0.596，每点 -6）；价格柱状图在面板左下（y≈0.675），金色柱=当前价格所在档位，第一根柱 x≈0.229~0.279 为「在售最低价」档，设最低价=点减号直到金柱移到第一根再点击锁定；「预期收入」@ (0.646,0.646)；「上架」确认 (0.683,0.693)。本面板无键盘数量输入框，数量只能靠滑块/加减号

## 安全

- 自动下单违反游戏条款，封号风险自负
- 只读干跑（`dryrun`）不点击，先逐界面验证再启用真实点击
- 每次游戏更新后 UI 可能变化，需重新 calibrate

## 目录整理（2026-08-13）

- 历史截图、调试图与开源研究仓库已移到 `../df_trader_archive/`（`github_research/`、`screenshots/`、`user_shots/`），本项目目录保持轻量（约 7MB），确认无用后可整目录删除。
- `calibrate.py` 默认改用 Windows 原生 OCR（约 0.5s），需要更全识别时用 `python calibrate.py --engine easy`。
- 每次运行前刷新 kkrb 数据的网络超时已从 30s 降到 10s，断网时不再长时间卡住。
- 数据新鲜度：本地库最新价 <30 分钟时跳过 kkrb 拉取（`runner.run_once`），常规重复运行不再等网络。
- 买/卖流程的固定等待微调（搜索加载 2.2s→1.8s、面板确认等 1.0~1.5s→0.8~1.2s），单轮省约 5~8s；随机化人机等待保持不变。
