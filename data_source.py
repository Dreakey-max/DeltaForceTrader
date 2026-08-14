"""kkrb.net（三角洲一图流）公开接口客户端。"""
import http.cookiejar
import json
import ssl
import time
import urllib.parse
import urllib.request

BASE = "https://www.kkrb.net"
UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/125.0.0.0 Safari/537.36"
)

# 数据页面定义（route / page / api）
PAGES = {
    "ammo_pl": {
        "viewpage": "view/market/ammo_price_pl",
        "page": "pages/market/ammo_price_pl.html?t=1748868320",
        "api": "getAmmoPLData",
    },
    "hot_curve": {
        "viewpage": "view/market/hot_ammo_price_curve",
        "page": "pages/market/hot_ammo_price_curve.html?t=1760032300",
        "api": "getHAPriceCurveData",
    },
}


class KKRB:
    def __init__(self):
        ctx = ssl.create_default_context()
        ctx.check_hostname = False
        ctx.verify_mode = ssl.CERT_NONE
        self.cj = http.cookiejar.CookieJar()
        self.opener = urllib.request.build_opener(
            urllib.request.HTTPCookieProcessor(self.cj),
            urllib.request.HTTPSHandler(context=ctx),
        )

    def _request(self, url, data=None, ref=None):
        headers = {"User-Agent": UA, "Accept": "*/*", "X-Requested-With": "XMLHttpRequest"}
        headers["Referer"] = ref or BASE + "/"
        body = urllib.parse.urlencode(data or {}).encode() if data is not None else None
        req = urllib.request.Request(url, data=body, headers=headers)
        # 网络异常时快速失败（原 30s 会让每次运行前刷新卡很久）
        with self.opener.open(req, timeout=10) as resp:
            raw = resp.read()
            ctype = resp.headers.get("Content-Type", "").lower()
        if "json" not in ctype:
            return raw.decode("utf-8", "replace")
        return json.loads(raw.decode("utf-8", "replace"))

    def get_menu(self):
        return self._request(
            BASE + "/getMenu",
            data={"globalData": "false"},
            ref=BASE + "/",
        )

    def warmup(self, key):
        conf = PAGES[key]
        ref = BASE + "/?viewpage=" + urllib.parse.quote(conf["viewpage"])
        self._request(BASE + "/", ref=ref)
        self.get_menu()
        self._request(BASE + "/" + conf["page"], ref=ref)
        time.sleep(0.8)
        return ref

    def fetch(self, key):
        conf = PAGES[key]
        ref = self.warmup(key)
        return self._request(BASE + "/" + conf["api"], data={}, ref=ref)


def ammo_pl_to_rows(payload, source="kkrb"):
    """getAmmoPLData → [(item, ts, price, source), ...]，含 priceCurve 与当前价。"""
    rows = []
    now = time.strftime("%Y-%m-%dT%H:%M:%S")
    for it in payload.get("data", []):
        name = it.get("itemName")
        if not name:
            continue
        cur = it.get("currectPrice")
        if cur:
            rows.append((name, now, int(cur), source))
        for ts, price in (it.get("priceCurve") or {}).items():
            if price:
                iso = f"{ts[:4]}-{ts[4:6]}-{ts[6:8]}T{ts[8:10]}:{ts[10:12]}:00"
                rows.append((name, iso, int(price), source))
    return rows
