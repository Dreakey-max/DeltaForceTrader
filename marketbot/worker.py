# -*- coding: utf-8 -*-
"""MarketBot 循环工作线程与热键监听。

逻辑与 DeltaForceMarketBot/DFMarketBot.py 中的 Worker / KeyMonitor 保持一致
（只把 PyQt 的 QThread/QObject/QMutex 换成 Python threading，避免引入 PyQt5
依赖），核心循环、价格判定、购买/刷新决策均未改动。
"""
import threading
import time

from marketbot.utils import get_mouse_position, mouse_click

try:
    import keyboard
except Exception:
    keyboard = None


class Mutex:
    """QMutex 兼容封装：提供 lock()/unlock()，内部基于 threading.Lock。

    原版 Worker 使用 PyQt 的 QMutex（lock/unlock），这里用同名接口包装
    threading.Lock（acquire/release），循环代码无需任何改动。
    """

    def __init__(self):
        self._lock = threading.Lock()

    def lock(self):
        self._lock.acquire()

    def unlock(self):
        self._lock.release()


class KeyMonitor:
    """监听 F8/F9：F8=记录鼠标位置并开始循环，F9=停止循环。"""

    def __init__(self, on_key):
        self.on_key = on_key
        self.enabled = False
        self.error = None
        if keyboard is None:
            self.error = "keyboard 库不可用"
            return
        try:
            keyboard.on_press(self.handle_key)
            self.enabled = True
        except Exception as e:
            self.error = str(e)

    def handle_key(self, event):
        if event.name == 'f8':
            self.on_key(0)
            print('开始循环')
        elif event.name == 'f9':
            self.on_key(1)
            print('停止循环')


class Worker(threading.Thread):
    def __init__(self, buybot):
        super().__init__(daemon=True)
        self.buybot = buybot
        self._is_running = False
        self.lock = Mutex()
        self.ideal_price = 0
        self.unacceptable_price = 0
        self.loop_gap = 0
        self.target_buy_number = 1
        self.is_convertible = True
        self.is_key_mode = False
        self.is_half_coin_mode = False
        self.mouse_position = []
        self.mouse_position_lock = Mutex()
        self.param_lock = Mutex()

    def record_mouse_position(self):
        """记录鼠标位置"""
        self.mouse_position_lock.lock()
        self.mouse_position = get_mouse_position()
        self.mouse_position_lock.unlock()

    def run(self):
        first_loop = True
        buy_number = 0
        while True:
            # 获取运行状态
            self.lock.lock()
            running = self._is_running
            self.lock.unlock()
            if first_loop == False:
                first_loop = True
            else:
                current_target_buy_number = self.target_buy_number
            if running:
                try:
                    # 获取当前参数值
                    self.param_lock.lock()
                    current_ideal = self.ideal_price
                    current_unacceptable = self.unacceptable_price
                    current_convertible = self.is_convertible
                    current_key_mode = self.is_key_mode
                    current_half_coin_mode = self.is_half_coin_mode
                    self.param_lock.unlock()

                    # 进入商品页面
                    mouse_click(self.mouse_position, num = 1)

                    # 获取商品价格
                    if current_half_coin_mode and (not first_loop) and (buy_number != 0):
                        # 使用哈夫币余额差值计算价格
                        try:
                            previous_balance_half_coin = self.buybot.balance_half_coin
                            current_balance_half_coin = self.buybot.detect_balance_half_coin()
                            lowest_price = (previous_balance_half_coin - current_balance_half_coin)/buy_number
                            if lowest_price == 0:
                                # 直接看市场底价
                                lowest_price = self.buybot.detect_price(is_convertible=current_convertible, debug_mode=False)
                                print("上一次购买失败，直接看市场底价:", lowest_price, end=" ")
                            else:
                                print("哈夫币余额差值计算价格:", lowest_price, end=" ")
                        except:
                            # 直接看市场底价
                            lowest_price = self.buybot.detect_price(is_convertible=current_convertible, debug_mode=False)
                            print("余额计算出现异常，直接看市场底价:", lowest_price, end=" ")
                    else:
                        # 直接看市场底价
                        lowest_price = self.buybot.detect_price(is_convertible=current_convertible, debug_mode=False)
                        print("直接看市场底价:", lowest_price, end=" ")

                    if current_key_mode:
                        # 钥匙卡模式
                        if lowest_price > current_ideal:
                            print('当前价格：', lowest_price, '高于理想价格', current_ideal, ' 免费刷新价格')
                            self.buybot.freerefresh(good_postion=self.mouse_position)
                        else:
                            print('当前价格：', lowest_price, '低于理想价格', current_ideal, ' 购买1次', end='')
                            self.buybot.buy_new(is_convertible = self.is_convertible, target_buy_number = 1)
                            current_target_buy_number -= 1
                            if current_target_buy_number == 0: # 购买结束
                                self.set_running(False)
                                print(',达到购买数量，购买结束')
                            else:
                                print(',剩余购买次数{0}'.format(current_target_buy_number))
                    else:
                        # 正常模式
                        if lowest_price > current_unacceptable:
                            print('高于最高价格', current_unacceptable, ' 免费刷新价格')
                            self.buybot.freerefresh(good_postion=self.mouse_position)
                            buy_number = 0
                        elif lowest_price > current_ideal:
                            print('高于理想价格', current_ideal, ' 刷新价格')
                            self.buybot.refresh(is_convertible=current_convertible)
                            buy_number = 31 #原始值为 购买子弹价格/1 ，修改为 购买子弹价格/31
                        else:
                            print('低于理想价格', current_ideal, ' 开始购买')
                            self.buybot.buy(is_convertible=current_convertible)
                            buy_number = 200

                    # 标记为非第一次循环
                    if first_loop == True:
                        first_loop = False
                except Exception as e:
                    if str(e) == '识别失败':  # 识别失败, 建议检查物品是否可兑换
                        time.sleep(self.loop_gap / 1000)
                        self.buybot.freerefresh(good_postion=self.mouse_position)
                    else:
                        print(f"操作失败: {str(e)}")
                time.sleep(self.loop_gap / 1000)
            else:
                time.sleep(0.1)
                # 标记为第一次循环
                if first_loop == False:
                    first_loop = True
                    buy_number = 0

    def update_params(self, ideal, unacceptable, convertible, key_mode, half_coin_mode, loop_gap, target_buy_number):
        """线程安全更新参数"""
        self.param_lock.lock()
        self.ideal_price = ideal
        self.unacceptable_price = unacceptable
        self.loop_gap = loop_gap
        self.target_buy_number = target_buy_number
        self.is_convertible = convertible
        self.is_key_mode = key_mode
        self.is_half_coin_mode = half_coin_mode
        self.param_lock.unlock()

    def set_running(self, state):
        """线程安全更新运行状态"""
        self.lock.lock()
        self._is_running = state
        self.lock.unlock()
