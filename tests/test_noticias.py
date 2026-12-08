"""Noticias por RSS/Atom (sin red: fuentes simuladas) y saludo."""
import time
from datetime import datetime

from _apoyo import fresh_dir

import tars_noticias as N

NOW = time.time()
RFC = time.strftime("%a, %d %b %Y %H:%M:%S +0000", time.gmtime(NOW - 3600))
RSS_GOOGLE = f"""<?xml version="1.0"?><rss><channel><title>Google Noticias</title>
<item><title>Nueva GPU arrasa en benchmarks - Xataka</title><link>https://news.google.com/a</link><pubDate>{RFC}</pubDate></item>
<item><title>Nueva GPU arrasa en los benchmarks - Hipertextual</title><link>https://news.google.com/b</link><pubDate>{RFC}</pubDate></item>
<item><title>El Madrid gana otra vez - Marca</title><link>https://news.google.com/c</link><pubDate>{RFC}</pubDate></item>
</channel></rss>""".encode()
ATOM = f"""<?xml version="1.0"?><feed xmlns="http://www.w3.org/2005/Atom"><title>Mi blog</title>
<entry><title>Sale el parche 2.1 &amp; más</title><link href="https://blog.example/p21"/><updated>{datetime.utcfromtimestamp(NOW - 600).isoformat()}Z</updated></entry>
</feed>""".encode()


def fake_fetch(url, timeout=6):
    if "blog.example" in url:
        return ATOM
    if "rompe" in url:
        raise OSError("sin red")
    return RSS_GOOGLE


def test_parseo_rss_y_atom():
    items = N.parse_feed(RSS_GOOGLE, "tecnología")
    assert items[0]["title"] == "Nueva GPU arrasa en benchmarks" and items[0]["source"] == "Xataka"
    atom = N.parse_feed(ATOM)
    assert atom[0]["title"] == "Sale el parche 2.1 & más" and atom[0]["link"] == "https://blog.example/p21"
    assert N.parse_feed(b"esto no es xml") == []
    assert N.parse_feed(b'<?xml version="1.0"?><!DOCTYPE x [<!ENTITY a "aaaa">]><rss/>') == []


def test_fuentes_configurables_cache_y_exclusiones():
    settings = {"news": {"region": "MX", "topics": ["videojuegos"], "feeds": ["https://blog.example/feed",
                                                                            "https://rompe.example/rss"],
                         "exclude": ["madrid"], "count": 5}}
    srcs = N.sources(N.cfg_of(settings))
    assert any("gl=MX" in u for u, _ in srcs) and any(t == "videojuegos" for _, t in srcs)
    cache = fresh_dir() / "noticias.json"
    items = N.get_news(settings, cache_path=cache, fetch=fake_fetch, now=NOW)
    titles = [i["title"] for i in items]
    assert "Sale el parche 2.1 & más" in titles
    assert not any("Madrid" in t for t in titles)                       # excluida
    assert sum("GPU" in t for t in titles) == 1                         # sin duplicados
    calls = []
    N.get_news(settings, cache_path=cache, fetch=lambda u, timeout=6: calls.append(u) or b"", now=NOW + 60)
    assert calls == []                                                  # sale de la caché
    topic = N.sources(N.cfg_of(settings), topic="fórmula 1")
    assert len(topic) == 1 and "q=f%C3%B3rmula+1" in topic[0][0]


def test_saludo_local():
    g = N.local_greeting("Matteo", now=datetime(2026, 10, 30, 9, 0))      # viernes por la mañana
    assert g.startswith("Buenos días, Matteo") and "Viernes" in g
    assert N.time_greeting(datetime(2026, 1, 1, 22, 0)) == "Buenas noches"
