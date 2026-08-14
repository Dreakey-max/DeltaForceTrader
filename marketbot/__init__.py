"""DeltaForceMarketBot 核心逻辑（融合进三角洲交易助手）。

`BuyBot.py` / `utils.py` 与上游仓库保持一致，仅调整 import 路径；
`worker.py` 将 PyQt 的 QThread/QObject 换成 Python threading，
循环判定与购买决策逻辑原样保留。
"""
