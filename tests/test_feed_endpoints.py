"""币安行情站点容错：候选列表、自动切换、重试上限、当前站点记录。"""
import httpx
import pytest

from web import binance_feed, binance_spot


class Resp:
    def __init__(self, status, data=None):
        self.status_code = status
        self._data = data

    def json(self):
        if self._data is None:
            raise ValueError('not json')
        return self._data


class Client:
    """按 URL 返回预设结果；未配置的 URL 记为失败。"""

    def __init__(self, responses):
        self.responses = responses
        self.calls = []

    def get(self, url, params=None):
        self.calls.append(url)
        result = self.responses.get(url, httpx.ConnectError('unreachable'))
        if isinstance(result, Exception):
            raise result
        return result


@pytest.fixture
def feed(monkeypatch):
    monkeypatch.delenv('BINANCE_FUTURES_BASES', raising=False)
    monkeypatch.delenv('BINANCE_FUTURES_API_BASE', raising=False)
    monkeypatch.setattr(binance_feed, '_ACTIVE', None)
    monkeypatch.setattr(binance_feed.time, 'sleep', lambda _s: None)
    return binance_feed


def price_url(base):
    return base + '/fapi/v1/ticker/price'


def test_candidates_config_first_and_dedup(feed, monkeypatch):
    monkeypatch.setenv('BINANCE_FUTURES_BASES',
                       ' https://mirror-a.example , https://www.binance.com ,https://mirror-b.example/')
    bases = feed.candidate_bases()
    assert bases[:3] == ('https://mirror-a.example', 'https://www.binance.com',
                         'https://mirror-b.example')
    assert len(bases) == len(set(bases))
    assert feed.endpoint_info()['configured'] is True


def test_failover_on_network_timeout_and_451(feed, monkeypatch):
    monkeypatch.setenv('BINANCE_FUTURES_BASES', 'https://a.example,https://b.example,https://c.example')
    bases = feed.candidate_bases()
    client = Client({
        price_url(bases[0]): httpx.ConnectError('boom'),
        price_url(bases[1]): httpx.ReadTimeout('slow'),
        price_url(bases[2]): Resp(451, {'msg': 'restricted'}),
        price_url(bases[3]): Resp(200, {'price': '2512.5'}),
    })
    monkeypatch.setattr(feed, '_client', client)

    assert feed.price('ETHUSDT') == 2512.5
    assert feed.active_base() == bases[3]
    assert feed.endpoint_info()['active'] == bases[3]
    assert client.calls == [price_url(b) for b in bases[:4]]

    # 成功的站点下次优先使用，不再先撞失败站点
    client.responses[price_url(bases[3])] = Resp(200, {'price': '2600'})
    client.calls.clear()
    assert feed.price('ETHUSDT') == 2600
    assert client.calls == [price_url(bases[3])]


def test_retry_rounds_capped(feed, monkeypatch):
    monkeypatch.setenv('BINANCE_FUTURES_BASES', 'https://a.example,https://b.example')
    client = Client({})
    monkeypatch.setattr(feed, '_client', client)
    with pytest.raises(feed.FeedUnavailable):
        feed.price('ETHUSDT')
    assert len(client.calls) == len(feed.candidate_bases()) * feed.MAX_ROUNDS
    assert feed.MAX_ROUNDS == 2


def test_bad_request_not_retried(feed, monkeypatch):
    monkeypatch.setenv('BINANCE_FUTURES_BASES', 'https://a.example')
    client = Client({price_url('https://a.example'): Resp(400, {'msg': 'bad symbol'})})
    monkeypatch.setattr(feed, '_client', client)
    with pytest.raises(feed.FeedError) as exc:
        feed.price('NOPE')
    assert not isinstance(exc.value, feed.FeedUnavailable)
    assert len(client.calls) == 1


def test_spot_uses_own_candidates_and_active_site(monkeypatch):
    monkeypatch.delenv('BINANCE_API_BASE', raising=False)
    monkeypatch.delenv('BINANCE_SPOT_API_BASE', raising=False)
    monkeypatch.setattr(binance_spot, '_ACTIVE', None)
    monkeypatch.setattr(binance_feed.time, 'sleep', lambda _s: None)
    bases = binance_spot.candidate_bases()
    client = Client({
        bases[0] + '/api/v3/ticker/price': httpx.ConnectTimeout('slow'),
        bases[1] + '/api/v3/ticker/price': Resp(200, {'price': '2500'}),
    })
    monkeypatch.setattr(binance_spot, '_client', client)

    assert binance_spot.price('ETHUSDT') == 2500
    assert binance_spot.active_base() == bases[1]
    assert binance_spot.endpoint_info()['active'] == bases[1]
