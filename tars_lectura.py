"""TARS · herramientas de SOLO LECTURA: ver carpetas, leer archivos, buscar archivos y leer páginas web.

Nada de este módulo cambia nada en el PC. Aun así, lo que se lee viaja al modelo, así que hay límites:
  • nunca se leen los datos de TARS, carpetas de credenciales ni archivos que suelen guardar secretos;
  • lo que parece una clave dentro de un archivo normal se tapa antes de salir;
  • las webs solo son http(s) públicas: ni tu red local ni tu propio PC, tampoco tras una redirección.
"""
from __future__ import annotations

import fnmatch
import html
import http.client
import ipaddress
import os
import re
import socket
import ssl
import urllib.error
import urllib.parse
import urllib.request
import zipfile
from datetime import datetime
from html.parser import HTMLParser
from pathlib import Path
from xml.etree import ElementTree

import tars_salidas as _salidas

MAX_CHARS = 6000                  # por lectura (el cerebro local solo tiene 8.192 tokens de contexto)
MAX_FILE_BYTES = 20 * 2**20
MAX_XML_BYTES = 40 * 2**20        # contenido descomprimido de un .docx/.xlsx
MAX_WEB_BYTES = 2 * 2**20
MAX_LIST = 80
MAX_SCAN = 40_000                 # entradas miradas como mucho al buscar
WEB_TIMEOUT = 15

SECRET_NAMES = ("*.pem", "*.key", "*.pfx", "*.p12", "*.ppk", "*.kdbx", "*.kdb", "*.jks", "*.keystore", "*.ovpn",
                ".env", ".env.*", "*.env", "id_rsa*", "id_ed25519*", "id_ecdsa*", "id_dsa*", "credentials*",
                "credenciales*", "cookies*", "login data*", "wallet.dat", ".netrc", "_netrc", ".git-credentials",
                ".npmrc", ".pypirc", "config.local.json", "secrets.*", "contraseñas*", "passwords*")
SKIP_DIRS = {"node_modules", "__pycache__", ".git", ".venv", "venv", "appdata", "$recycle.bin", ".cache"}
_SECRET_TEXT = (
    re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----.*?(?:-----END [A-Z ]*PRIVATE KEY-----|\Z)", re.S),
    re.compile(r"\b(?:sk|pk|rk)[-_][A-Za-z0-9_\-]{16,}|\bgh[pousr]_[A-Za-z0-9]{20,}|\bgithub_pat_\w{20,}|"
               r"\beyJ[\w\-]{8,}\.[\w\-]{8,}\.[\w\-]*|\bAKIA[0-9A-Z]{16}\b|\bAIza[\w\-]{30,}|\bxox[abprs]-[\w\-]{10,}|\b\d{6,}:[A-Za-z0-9_\-]{30,}"),
)
# «password=…», «"password": "…"», «DB_PASSWORD: …». «clave» es una palabra corriente: solo si el valor lleva cifras.
_SECRET_PAIR = re.compile(
    r"(?i)((?<![a-z0-9])(?:[\w\-]*[_\-])?(?:password|passwd|pwd|contraseña|contrasena|secret|token|api[_\-]?key|"
    r"clave(?=[\"']?\s*[=:]\s*[\"']?[^\s\"',;]*\d)))([\"']?\s*[=:]\s*)[\"']?[^\s\"',;]{6,}")


def hide_secrets(text):
    for rx in _SECRET_TEXT:
        text = rx.sub("«clave oculta»", text)
    return _SECRET_PAIR.sub(r"\1\2«oculto»", text)


def secret_file(path):
    name = Path(path).name.lower()
    return any(fnmatch.fnmatch(name, pat) for pat in SECRET_NAMES)


def _cut(text, start=0):
    """Trozo [start, start+MAX_CHARS) y, si queda más, cómo pedir el siguiente."""
    try:
        start = max(0, int(start or 0))
    except (TypeError, ValueError):
        start = 0
    part = text[start:start + MAX_CHARS]
    end = start + len(part)
    if end < len(text):
        part += f'\n… (caracteres {start}-{end} de {len(text)}; para seguir usa "desde": {end})'
    return part or "(no hay más texto a partir de ahí)"


# ---------------------------------------------------------------- archivos
def _zip_xml(z, name):
    info = z.getinfo(name)
    if info.file_size > MAX_XML_BYTES:
        raise ValueError("el documento es demasiado grande por dentro")
    return ElementTree.fromstring(z.read(name))


def _docx(path):
    w = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
    with zipfile.ZipFile(path) as z:
        root = _zip_xml(z, "word/document.xml")
    lines = []
    for p in root.iter(w + "p"):
        lines.append("".join((n.text or "") if n.tag == w + "t" else "\t" if n.tag == w + "tab" else ""
                             for n in p.iter()))
    return "\n".join(lines)


def _xlsx(path):
    m = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
    out = []
    with zipfile.ZipFile(path) as z:
        names = z.namelist()
        shared = []
        if "xl/sharedStrings.xml" in names:
            shared = ["".join(t.text or "" for t in si.iter(m + "t"))
                      for si in _zip_xml(z, "xl/sharedStrings.xml").iter(m + "si")]
        titles = []
        if "xl/workbook.xml" in names:
            titles = [s.get("name") for s in _zip_xml(z, "xl/workbook.xml").iter(m + "sheet")]
        sheets = sorted((n for n in names if re.fullmatch(r"xl/worksheets/sheet\d+\.xml", n)),
                        key=lambda n: int(re.search(r"\d+", n.rsplit("/", 1)[1]).group()))
        for i, name in enumerate(sheets[:12]):
            out.append(f"# Hoja: {titles[i] if i < len(titles) else i + 1}")
            for row in _zip_xml(z, name).iter(m + "row"):
                cells, col = [], 0
                for c in row.iter(m + "c"):
                    letters = re.match(r"[A-Z]+", c.get("r") or "")
                    if letters:                              # respeta las celdas vacías intermedias
                        want = 0
                        for ch in letters.group():
                            want = want * 26 + ord(ch) - 64
                        cells.extend([""] * min(200, max(0, want - 1 - col)))
                        col = want
                    v = c.find(m + "v")
                    if c.get("t") == "inlineStr":
                        val = "".join(t.text or "" for t in c.iter(m + "t"))
                    elif c.get("t") == "s" and v is not None and (v.text or "").isdigit() and int(v.text) < len(shared):
                        val = shared[int(v.text)]
                    else:
                        val = (v.text or "") if v is not None else ""
                    cells.append(val)
                if any(cells):
                    out.append(" | ".join(cells))
    return "\n".join(out)


def file_text(path):
    """Texto de un archivo (texto, código, CSV, .docx, .xlsx). Lanza ValueError si no es legible."""
    path = Path(path)
    if path.stat().st_size > MAX_FILE_BYTES:
        raise ValueError(f"pesa más de {MAX_FILE_BYTES // 2**20} MB")
    ext = path.suffix.lower()
    if ext in (".docx", ".xlsx", ".xlsm"):
        try:
            return _docx(path) if ext == ".docx" else _xlsx(path)
        except (zipfile.BadZipFile, KeyError, ElementTree.ParseError):
            raise ValueError("el documento está dañado o protegido con contraseña")
    data = path.read_bytes()
    if data[:2] in (b"\xff\xfe", b"\xfe\xff"):
        return data.decode("utf-16", errors="replace")
    if b"\0" in data[:8192]:
        raise ValueError(f"no es un archivo de texto ({ext or 'sin extensión'}); leo texto, código, CSV, .docx y .xlsx")
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError:
        return data.decode("cp1252", errors="replace")


def read_file(path, start=0):
    path = Path(path)
    if secret_file(path):
        return False, f"«{path.name}» suele guardar claves o contraseñas: no lo leo."
    if not path.is_file():
        return False, f"No existe el archivo «{path}»."
    try:
        text = hide_secrets(file_text(path))
    except (ValueError, OSError) as exc:
        return False, f"No pude leer «{path.name}»: {exc}."
    return True, f"Leído «{path}» ({len(text)} caracteres).\n{_cut(text, start)}"


def _size(n):
    return f"{n / 2**20:.1f} MB" if n >= 2**20 else f"{n / 1024:.0f} KB" if n >= 1024 else f"{n} B"


def list_dir(path):
    path = Path(path)
    if not path.is_dir():
        return False, f"No existe la carpeta «{path}»."
    rows = []
    try:
        for e in os.scandir(path):
            try:
                st = e.stat(follow_symlinks=False)
                rows.append((not e.is_dir(follow_symlinks=False), e.name, st.st_size, st.st_mtime))
            except OSError:
                continue
    except OSError as exc:
        return False, f"No pude abrir «{path}»: {exc.strerror or type(exc).__name__}."
    rows.sort(key=lambda r: (r[0], r[1].lower()))
    lines = [f"{'  ' if is_file else '[carpeta] '}{name}" +
             (f" · {_size(size)}" if is_file else "") + f" · {datetime.fromtimestamp(mt):%d/%m/%Y %H:%M}"
             for is_file, name, size, mt in rows[:MAX_LIST]]
    if len(rows) > MAX_LIST:
        lines.append(f"… y {len(rows) - MAX_LIST} más")
    return True, f"Carpeta «{path}»: {len(rows)} elementos.\n" + ("\n".join(lines) or "(vacía)")


def find_files(root, pattern, allowed=lambda p: True):
    """Archivos cuyo nombre contiene `pattern` (o encaja si lleva * o ?), los más recientes primero."""
    root, pat = Path(root), str(pattern or "").strip().lower()
    if not pat:
        return False, "Falta qué buscar."
    if not root.is_dir():
        return False, f"No existe la carpeta «{root}»."
    glob = pat if any(c in pat for c in "*?") else f"*{pat}*"
    hits, seen = [], 0
    for base, dirs, files in os.walk(root):
        dirs[:] = [d for d in dirs if d.lower() not in SKIP_DIRS and not d.startswith(".")
                   and allowed(Path(base) / d)]
        for name in files:
            seen += 1
            if fnmatch.fnmatch(name.lower(), glob):
                p = Path(base) / name
                try:
                    st = p.stat()
                    hits.append((st.st_mtime, st.st_size, p))
                except OSError:
                    pass
        if seen > MAX_SCAN:
            break
    hits.sort(key=lambda h: h[0], reverse=True)
    lines = [f"{p} · {_size(s)} · {datetime.fromtimestamp(m):%d/%m/%Y %H:%M}" for m, s, p in hits[:30]]
    more = f"\n… y {len(hits) - 30} más" if len(hits) > 30 else ""
    partial = " (búsqueda parcial: hay demasiados archivos)" if seen > MAX_SCAN else ""
    return True, f"{len(hits)} archivo(s) con «{pattern}» en «{root}»{partial}.\n" + "\n".join(lines) + more


# ---------------------------------------------------------------- webs
class NotPublic(OSError):
    """La dirección lleva a tu PC o a tu red local."""


def _public(ip):
    ip = ipaddress.ip_address(str(ip).split("%")[0])
    ip = getattr(ip, "ipv4_mapped", None) or ip
    return ip.is_global and not ip.is_multicast


def _check_host(host, port):
    """Antes de conectar: si el nombre lleva a una dirección privada, ni se intenta."""
    for *_, addr in socket.getaddrinfo(host, port, type=socket.SOCK_STREAM):
        if not _public(addr[0]):
            raise NotPublic("esa dirección es de tu red local o de tu PC")


def _check_peer(sock):
    if not _public(sock.getpeername()[0]):
        sock.close()
        raise NotPublic("esa dirección es de tu red local o de tu PC")


def _tls():
    """Certificados de Windows más los de certifi (a Windows a veces le falta alguno). Siempre se verifican."""
    ctx = ssl.create_default_context()
    try:
        import certifi
        ctx.load_verify_locations(certifi.where())
    except (ImportError, OSError, ssl.SSLError):
        pass
    return ctx


class _HTTP(http.client.HTTPConnection):
    def connect(self):                 # y se mira la IP REAL conectada, antes de enviar la petición
        _check_host(self.host, self.port)
        super().connect()
        _check_peer(self.sock)


class _HTTPS(http.client.HTTPSConnection):
    def connect(self):
        _check_host(self.host, self.port)
        super().connect()
        _check_peer(self.sock)


class _HTTPHandler(urllib.request.HTTPHandler):
    def http_open(self, req):
        return self.do_open(_HTTP, req)


class _HTTPSHandler(urllib.request.HTTPSHandler):
    def https_open(self, req):
        return self.do_open(_HTTPS, req, context=_tls())


class _Text(HTMLParser):
    SKIP = {"script", "style", "noscript", "svg", "template", "nav", "footer", "form", "iframe"}
    BLOCK = {"p", "br", "div", "li", "tr", "h1", "h2", "h3", "h4", "h5", "section", "article", "pre", "blockquote"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.out, self.skip, self.title, self._in_title = [], 0, "", False

    def handle_starttag(self, tag, attrs):
        if tag in self.SKIP:
            self.skip += 1
        elif tag == "title":
            self._in_title = True
        elif tag in self.BLOCK:
            self.out.append("\n")

    def handle_endtag(self, tag):
        if tag in self.SKIP:
            self.skip = max(0, self.skip - 1)
        elif tag == "title":
            self._in_title = False
        elif tag in self.BLOCK:
            self.out.append("\n")

    def handle_data(self, data):
        if self._in_title:
            self.title += data
        elif not self.skip:
            self.out.append(data)


def html_text(source):
    p = _Text()
    p.feed(source)
    p.close()
    text = re.sub(r"[ \t\xa0]+", " ", "".join(p.out))
    text = re.sub(r" ?\n[ \n]*", "\n", text).strip()
    return " ".join(p.title.split()), text


def read_web(url, start=0, opener=None):
    # tildes y espacios se escriben como en la barra del navegador
    url = urllib.parse.quote(str(url or "").strip(), safe=":/?#[]@!$&'()*+,;=%~")
    try:
        parts = urllib.parse.urlsplit(url)
        host = (parts.hostname or "").encode("idna").decode() if "%" not in (parts.hostname or "") else \
            urllib.parse.unquote(parts.hostname).encode("idna").decode()
        if parts.hostname and host != parts.hostname:
            url = parts._replace(netloc=host + (f":{parts.port}" if parts.port else "")).geturl()
            parts = urllib.parse.urlsplit(url)
    except ValueError:                           # también UnicodeError
        return False, "Esa dirección no es válida."
    if parts.scheme.lower() not in ("http", "https") or not parts.hostname:
        return False, "Solo leo direcciones http(s)."
    if parts.username or parts.password:
        return False, "No abro direcciones con usuario y contraseña dentro."
    # Sin proxy: con uno, la IP comprobada sería la del proxy y no la de la web.
    opener = opener or urllib.request.build_opener(urllib.request.ProxyHandler({}), _HTTPHandler, _HTTPSHandler)
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (compatible; lector-de-texto)",
                                               "Accept": "text/html,text/plain,application/json;q=0.9,*/*;q=0.5"})
    _salidas.note("web")
    try:
        with opener.open(req, timeout=WEB_TIMEOUT) as resp:
            kind = (resp.headers.get("Content-Type") or "").lower()
            if not any(k in kind for k in ("text/", "json", "xml")):
                return False, f"Esa dirección no es una página de texto ({kind.split(';')[0] or 'tipo desconocido'})."
            data = resp.read(MAX_WEB_BYTES)
            charset = resp.headers.get_content_charset() or "utf-8"
    except urllib.error.HTTPError as exc:
        return False, f"La web respondió con el error {exc.code}."
    except (urllib.error.URLError, OSError, ValueError, http.client.HTTPException) as exc:
        reason = getattr(exc, "reason", exc)
        return False, f"No pude leer esa web: {str(reason)[:140] or type(exc).__name__}."
    try:
        raw = data.decode(charset, errors="replace")
    except LookupError:
        raw = data.decode("utf-8", errors="replace")
    title, text = html_text(raw) if "html" in kind else ("", html.unescape(raw) if "xml" in kind else raw)
    if not text.strip():
        return False, "La página no trae texto legible (seguramente se dibuja con JavaScript)."
    return True, f"Leída «{title or parts.hostname}» ({url[:160]}).\n{_cut(text, start)}"
