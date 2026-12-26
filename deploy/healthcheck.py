# 健康检查探针：容器 HEALTHCHECK 与外部监控共用。
# 判定"服务可用"= HTTP 200 + 行情已就绪（price 是数字、未处于 booting）。
# 不看 state.error：没配 AI Key 时该字段会有提示，但页面的行情/K 线仍然正常，
# 不应因此把容器判成不健康。
import json
import os
import sys
import urllib.request

PORT = os.environ.get("PORT", "8777")
URL = f"http://127.0.0.1:{PORT}/api/state"


def main() -> int:
    try:
        with urllib.request.urlopen(URL, timeout=5) as resp:
            if resp.status != 200:
                print(f"unhealthy: HTTP {resp.status}")
                return 1
            data = json.load(resp)
    except Exception as exc:
        print(f"unhealthy: {type(exc).__name__}: {exc}")
        return 1
    price = data.get("price")
    if data.get("booting") or not isinstance(price, (int, float)):
        print(f"unhealthy: booting={data.get('booting')} price={price}")
        return 1
    print(f"ok: {data.get('symbol')} {data.get('interval')} price={price}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
