"""默认行情标的：币安 ETHUSDT 永续合约（binance 源），现货源仍可用。"""
import json

from sim import config as C
from web import live


def test_default_market_is_eth_perpetual(tmp_path):
    assert live.DEFAULT_SOURCE == 'binance'
    assert live.DEFAULT_SYMBOL == 'ETHUSDT'
    assert live.SPOT_SOURCE == 'binance_spot'
    assert live.saved_market(tmp_path / 'missing.json') == ('ETHUSDT', '15m', 'binance')
    assert live._default_symbol('binance') == 'ETHUSDT'
    assert live._default_symbol('binance_spot') == 'ETHUSDT'
    assert live._presets('binance')[0] == 'ETHUSDT'
    assert live._presets('binance_spot')[0] == 'ETHUSDT'
    assert C.PRESET_SYMBOLS[0] == 'ETHUSDT'
    assert live._FEEDS['binance'] is live.F
    assert live._FEEDS['binance_spot'] is live.SPOT


def test_saved_settings_still_win(tmp_path):
    path = tmp_path / 'settings.json'
    path.write_text(json.dumps({'source': 'binance_spot', 'symbol': 'XAUTUSDT',
                                'interval': '1h'}), encoding='utf-8')
    assert live.saved_market(path) == ('XAUTUSDT', '1h', 'binance_spot')


def test_engine_defaults_and_config_expose_endpoint():
    e = live.LiveEngine(None, '15m', settings_path=None, heat_cache=None)
    assert (e.source, e.symbol) == ('binance', 'ETHUSDT')
    assert e._feed is live.F
    assert e.heat.feed is live.F                      # 合约热力图/成交量走合约接口
    assert e._heat_feeds['binance_spot'].feed is live.SPOT

    cfg = e.get_config()
    assert (cfg['source'], cfg['symbol']) == ('binance', 'ETHUSDT')
    assert cfg['endpoint']['active'] == live.F.active_base()
    assert cfg['endpoint']['max_rounds'] == live.F.MAX_ROUNDS
    assert set(cfg['endpoint']) == {'active', 'verified', 'candidates', 'configured', 'max_rounds'}
    assert 'free_pool' in cfg['model']

    res = e.request_switch(None, None, 'binance_spot', save_on_change=False)
    assert res['ok'] and e.switch_req['symbol'] == 'ETHUSDT'
