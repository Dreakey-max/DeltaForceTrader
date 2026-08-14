"""dry 演练图形菜单：鼠标选择弹种/方向/停止步骤，写入 _rehearse_args.json。"""
import json
import tkinter as tk
from tkinter import messagebox, ttk

import config


ITEMS = list(config.BULLETS.keys())


def main():
    root = tk.Tk()
    root.title("df_trader - DRY REHEARSAL（全程不点击）")
    root.geometry("540x570")
    root.resizable(False, False)

    tk.Label(root, text="弹种（可多选）", font=("Microsoft YaHei", 10, "bold")).pack(anchor="w", padx=12, pady=(12, 4))
    bullet_vars = {}
    for i, name in enumerate(ITEMS, 1):
        bullet_vars[i] = tk.IntVar()
        tk.Checkbutton(root, text=f"{i}. {name}", variable=bullet_vars[i],
                       anchor="w").pack(fill="x", padx=20)

    def set_all(val):
        for v in bullet_vars.values():
            v.set(val)

    sel_btns = tk.Frame(root)
    sel_btns.pack(pady=(2, 0))
    ttk.Button(sel_btns, text="全选", command=lambda: set_all(1)).pack(side="left", padx=8)
    ttk.Button(sel_btns, text="清空", command=lambda: set_all(0)).pack(side="left", padx=8)

    tk.Label(root, text="方向", font=("Microsoft YaHei", 10, "bold")).pack(anchor="w", padx=12, pady=(14, 4))
    side_var = tk.IntVar()  # 无默认选中
    tk.Radiobutton(root, text="1. 买入（交易行购买流程演练）", variable=side_var, value=1,
                   anchor="w").pack(fill="x", padx=20)
    tk.Radiobutton(root, text="2. 卖出（仓库网格直接识别子弹卖弹流程演练）", variable=side_var, value=2,
                   anchor="w").pack(fill="x", padx=20)

    tk.Label(root, text="停止步骤", font=("Microsoft YaHei", 10, "bold")).pack(anchor="w", padx=12, pady=(14, 4))
    until_var = tk.IntVar()  # 无默认选中
    tk.Radiobutton(root, text="1. 保守：买入=停在详情页核对价格；卖出=打开上架面板",
                   variable=until_var, value=1, anchor="w").pack(fill="x", padx=20)
    tk.Radiobutton(root, text="2. 多走一步：买入=数量拉满后停；卖出=选好最低档后停",
                   variable=until_var, value=2, anchor="w").pack(fill="x", padx=20)

    def start():
        selected = [ITEMS[i - 1] for i, v in bullet_vars.items() if v.get()]
        if not selected:
            messagebox.showwarning("提示", "请至少勾选一个弹种")
            return
        if not (side_var.get() and until_var.get()):
            messagebox.showwarning("提示", "请完整选择：方向 / 停止步骤")
            return
        with open("_rehearse_args.json", "w", encoding="utf-8") as f:
            json.dump({"items": selected, "side": side_var.get(), "until": until_var.get()},
                      f, ensure_ascii=False)
        root.destroy()

    def cancel():
        root.destroy()
        raise SystemExit(1)

    btns = tk.Frame(root)
    btns.pack(pady=18)
    ttk.Button(btns, text="开始（Start）", command=start).pack(side="left", padx=12)
    ttk.Button(btns, text="取消（Cancel）", command=cancel).pack(side="left", padx=12)

    root.mainloop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
