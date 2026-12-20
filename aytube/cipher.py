"""
aytube.cipher - Signature and n-parameter deciphering for YouTube streams.

Uses pure-Python array ops when available and a small Node.js runner
for obfuscated TVHTML5 / base.js player scripts.
"""

from __future__ import annotations

import atexit
import ast
import base64
import hashlib
import json
import os
import re
import shutil
import subprocess
import tempfile
import threading
import urllib.parse
from pathlib import Path
from typing import Any, Callable

# Cipher URL helpers

_SOLVER_MEM_CACHE: dict[str, "_PlayerSolver"] = {}
_CACHE_DIR = Path(os.path.expanduser("~/.cache/aytube"))
_WORKER_LOCK = threading.Lock()
_WARM_WORKER: tuple[subprocess.Popen[bytes], str] | None = None


def _stop_warm_worker() -> None:
    global _WARM_WORKER
    if _WARM_WORKER is None:
        return
    proc, _ = _WARM_WORKER
    _WARM_WORKER = None
    for stream in (proc.stdin, proc.stdout):
        if stream is not None:
            try:
                stream.close()
            except Exception:
                pass
    try:
        if proc.poll() is None:
            proc.kill()
        proc.wait(timeout=1.0)
    except Exception:
        pass


def close_cipher_workers() -> None:
    """Terminate any warm Node cipher worker process."""
    with _WORKER_LOCK:
        _stop_warm_worker()


atexit.register(close_cipher_workers)


def decode_signature_cipher(cipher_str: str) -> dict[str, str]:
    """
    Parse a YouTube signatureCipher query string.
    Note: Must NOT unquote before parse_qs to avoid splitting embedded & within url.
    """
    params = urllib.parse.parse_qs(cipher_str)
    return {k: (params[k][0] if params.get(k) else "") for k in ("s", "sp", "url", "n")}


def resolve_signature_format(fmt: dict) -> str:
    """Extract full stream URL from format dictionary."""
    raw_cipher = fmt.get("signatureCipher") or fmt.get("cipher")
    if raw_cipher:
        parts = decode_signature_cipher(raw_cipher)
        base_url = parts.get("url", "")
        sp = parts.get("sp", "signature")
        sig = parts.get("s", "")
        if base_url and sig:
            sep = "&" if "?" in base_url else "?"
            return f"{base_url}{sep}{sp}={urllib.parse.quote(sig, safe='')}"
        return base_url

    if fmt.get("url"):
        url_str = fmt["url"]
        sig = fmt.get("s", "")
        sp = fmt.get("sp", "signature")
        if sig:
            sep = "&" if "?" in url_str else "?"
            url_str = f"{url_str}{sep}{sp}={urllib.parse.quote(sig, safe='')}"
        return url_str

    return ""


def has_cipher(all_formats: list[dict]) -> bool:
    """Check if any format contains encrypted signature parameters."""
    return any(fmt.get("signatureCipher") or fmt.get("cipher") or fmt.get("s") for fmt in all_formats)


def has_n_parameter(all_formats: list[dict]) -> bool:
    """Check if formats require n-parameter anti-throttling deciphering."""
    for fmt in all_formats:
        cipher = fmt.get("signatureCipher") or fmt.get("cipher") or ""
        url = fmt.get("url", "")
        if "&n=" in cipher or "?n=" in cipher or "&n=" in url or "?n=" in url or fmt.get("n"):
            return True
    return False


def apply_n_parameter(url: str, n_value: str, n_func: Callable | None) -> str:
    """Transform and update the n-parameter in the stream URL to avoid download throttling."""
    if not n_value or not n_func:
        return url
    try:
        new_n = decipher_n(n_func, n_value)
        if new_n and new_n != n_value:
            encoded_n = urllib.parse.quote(new_n, safe="")
            if re.search(r"([?&])n=[^&]+", url):
                url = re.sub(r"([?&])n=[^&]+", rf"\g<1>n={encoded_n}", url)
            else:
                sep = "&" if "?" in url else "?"
                url = f"{url}{sep}n={encoded_n}"
    except Exception:
        pass
    return url


# Legacy pure-Python array cipher

def _node_binary() -> str | None:
    return shutil.which("node")


def _b64_decode(s: str) -> bytes | None:
    for variant in [s, s.replace("-", "+").replace("_", "/")]:
        try:
            pad = 4 - len(variant) % 4
            if pad < 4:
                variant = variant + "=" * pad
            raw = base64.b64decode(variant)
            if len(raw) >= 8:
                return raw
        except Exception:
            continue
    return None


def _try_base64_sig(s: str) -> str | None:
    raw = _b64_decode(s)
    if raw:
        try:
            text = raw.decode("utf-8", errors="strict")
            if all(c.isprintable() or c.isspace() for c in text):
                return text
        except UnicodeDecodeError:
            pass
    return None


def _parse_op(body: str) -> dict[str, Any] | None:
    body = body.strip()
    if re.search(r'a\.reverse\s*\(\s*\)', body):
        return {"op": "reverse"}
    m = re.search(r'a\.splice\s*\(\s*0\s*,\s*(\d+)\s*\)', body)
    if m:
        return {"op": "splice", "n": int(m.group(1))}
    m = re.search(r'a\.splice\s*\(\s*(\d+)\s*,\s*(\d+)\s*\)', body)
    if m:
        return {"op": "slice", "start": int(m.group(1)), "end": int(m.group(1)) + int(m.group(2))}
    m = re.search(r'a\s*=\s*a\.slice\s*\(\s*(\d+)\s*\)', body)
    if m:
        return {"op": "slice", "start": int(m.group(1)), "end": None}
    m = re.search(
        r'var\s+\w+\s*=\s*a\[(\d+)\];\s*'
        r'a\[(\d+)\]\s*=\s*a\[(\d+)%?a\.length\];\s*'
        r'a\[(\d+)\]\s*=\s*\w+', body
    )
    if m:
        return {"op": "swap", "i": int(m.group(1)), "j": int(m.group(4))}
    return None


def _extract_ops(js: str) -> tuple[list[dict] | None, str | None]:
    arr_re = re.compile(
        r'var\s+([A-Za-z_$][A-Za-z0-9_$]*)\s*=\s*\[\s*'
        r'(?:function\s*\([^)]*\)\s*\{[^}]+\}[,\s]*){2,}'
        r'\]\s*;', re.DOTALL
    )
    m = arr_re.search(js)
    if not m:
        return None, None

    var_name = m.group(1)
    start = js.find(f"var {var_name} = [")
    if start < 0:
        return None, None

    bracket_start = js.index("[", start)
    depth = 0
    i = bracket_start
    while i < len(js):
        ch = js[i]
        if ch == "[":
            depth += 1
        elif ch == "]":
            depth -= 1
            if depth == 0:
                break
        elif ch in ('"', "'"):
            q = ch
            i += 1
            while i < len(js) and js[i] != q:
                if js[i] == "\\":
                    i += 1
                i += 1
        i += 1

    if depth != 0:
        return None, None

    arr_str = js[bracket_start:i + 1]
    func_re = re.compile(r'function\s*\([^)]*\)\s*\{([^}]+)\}')
    bodies = func_re.findall(arr_str)

    ops = []
    for body in bodies:
        op = _parse_op(body.strip())
        if op:
            ops.append(op)

    return (ops if ops else None), var_name


def _build_python_cipher(ops: list[dict], name: str = "decipher") -> Callable:
    def cipher(sig: str) -> str:
        s = list(sig)
        for op in ops:
            if op["op"] == "reverse":
                s.reverse()
            elif op["op"] == "splice":
                n = min(op["n"], len(s))
                del s[:n]
            elif op["op"] == "slice":
                end = op["end"] if op["end"] is not None else len(s)
                s = s[op["start"]:end]
            elif op["op"] == "swap":
                i, j = op["i"], op["j"]
                if s:
                    j %= len(s)
                    s[i], s[j] = s[j], s[i]
        return "".join(s)

    cipher.__name__ = name
    return cipher


# Player JS solver (TVHTML5 & Web base.js)

_CIPHER_OBJ_RE = re.compile(
    r'var\s+([A-Za-z0-9_$]+)\s*=\s*\{\s*'
    r'(?:[A-Za-z0-9_$]+\s*:\s*function\([^)]*\)\s*\{[^}]+\}\s*,?\s*){3}\}\s*;'
)


def _extract_tv_solver_bundle(js: str) -> str | None:
    """
    Extract a self-contained ~13 KB JS bundle for sig + n from tv-player-ias.js
    (and compatible standalone player bundles).
    """
    m_tbl = re.search(
        r'var\s+([A-Za-z0-9_$]+)\s*=\s*"([^"]*signatureCipher[^"]*)"\.split\("([^"]+)"\)\s*,',
        js,
    )
    if not m_tbl:
        return None

    tbl_name, tbl_raw, sep = m_tbl.group(1), m_tbl.group(2), m_tbl.group(3)
    tbl = tbl_raw.split(sep)
    if "join" not in tbl or "" not in tbl:
        return None
    join_idx = tbl.index("join")

    end_m = re.search(r'[A-Za-z0-9_$]+\s*=\s*typeof\s+Object\.create', js[m_tbl.start():])
    if not end_m:
        return None

    top_block = re.sub(r',\s*$', ';', js[m_tbl.start():m_tbl.start() + end_m.start()])

    # Declare any external typeof-undefined guards as truthy so the n-solver executes
    guards = set(
        re.findall(
            r'typeof\s+([A-Za-z0-9_$]+)\s*===\s*' + re.escape(tbl_name) + r'\[[A-Za-z0-9_$]+\^\d+\]',
            top_block,
        )
    )
    guard_decls = "\n".join(f"var {g} = 1;" for g in sorted(guards))

    # Cipher swap/splice/reverse helper object (var ta={...};)
    ta_m = _CIPHER_OBJ_RE.search(js)
    if not ta_m:
        return None
    ta_code = ta_m.group(0)

    # Signature call expression: e.g. ua(26,8738,Ra(1,3613,g.s))
    sig_m = re.search(
        r'([A-Za-z0-9_$]+\(\d+,\d+,[A-Za-z0-9_$]+\(\d+,\d+,([A-Za-z0-9_$]+)\.s\)\))',
        js,
    )
    if not sig_m:
        return None
    sig_expr = sig_m.group(1).replace(f"{sig_m.group(2)}.s", "s_in")

    # n-parameter solver inside top_block: fn=function(a,b,c,...){var k=b^a;if(!(a>>1&6))a:{...l[h[k^C1]](h[k^C2])}}
    pat_n = (
        r'([A-Za-z0-9_$]+)=function\(a,b,c[^)]*\)\{var\s+([A-Za-z0-9_$]+)=b\^a;\s*'
        r'if\(!\(a>>1&6\)\)a:\{.*?[A-Za-z0-9_$]+\[' + re.escape(tbl_name)
        + r'\[\2\^(\d+)\]\]\(' + re.escape(tbl_name) + r'\[\2\^(\d+)\]\)'
    )
    n_call = _find_n_transform_call(top_block, tbl, tbl_name)
    n_expr = "n_in"
    if n_call:
        function, first, second = n_call
        n_expr = f"{function}({first}, {second}, n_in)"
    else:
        nm = re.search(pat_n, top_block, re.DOTALL)
        if nm:
            b_val = int(nm.group(3)) ^ join_idx ^ 1
            n_expr = f"{nm.group(1)}(1, {b_val}, n_in)"

    return (
        f"{guard_decls}\n"
        f"{top_block}\n"
        f"{ta_code}\n"
        f"function __solveSig(s_in) {{ return s_in ? {sig_expr} : null; }}\n"
        f"function __solveN(n_in) {{ return n_in ? {n_expr} : null; }}\n"
    )


_VM_SHIM_HEADER = """\
'use strict';
const vm = require('vm');
const fs = require('fs');
const noop = () => {};
const el = () => ({style:{}, setAttribute:noop, appendChild:noop, addEventListener:noop, removeEventListener:noop, getElementsByTagName:()=>[], getContext:()=>null, cloneNode:()=>el()});
const doc = {
  createElement: el, createElementNS: el, getElementById: ()=>null,
  getElementsByTagName: ()=>[], querySelector: ()=>null, querySelectorAll: ()=>[],
  addEventListener: noop, removeEventListener: noop, cookie: '', domain: 'www.youtube.com',
  location: {href:'https://www.youtube.com/watch?v=dQw4w9WgXcQ', protocol:'https:', host:'www.youtube.com', hostname:'www.youtube.com', pathname:'/watch', search:'?v=dQw4w9WgXcQ'},
  documentElement: {style:{}},
};
const ctx = {
  window: null, self: null, globalThis: null, top: null, parent: null,
  document: doc, location: doc.location,
  navigator: {userAgent:'Mozilla/5.0', language:'en-US', languages:['en-US'], platform:'Linux x86_64', mediaCapabilities:{}},
  screen: {width:1920, height:1080},
  performance: {now:()=>Date.now(), timing:{navigationStart:Date.now()}},
  XMLHttpRequest: function(){ this.open=noop; this.send=noop; this.setRequestHeader=noop; },
  fetch: ()=>Promise.resolve({ok:false}),
  setTimeout: ()=>0, clearTimeout: noop, setInterval: ()=>0, clearInterval: noop,
  requestAnimationFrame: ()=>0, cancelAnimationFrame: noop,
  addEventListener: noop, removeEventListener: noop,
  localStorage: {getItem:()=>null, setItem:noop, removeItem:noop},
  sessionStorage: {getItem:()=>null, setItem:noop, removeItem:noop},
  URL, URLSearchParams, TextEncoder, TextDecoder, AbortController,
  console, Math, Date, JSON, Object, Array, String, Number, Boolean, RegExp,
  Error, TypeError, RangeError, Map, Set, WeakMap, WeakSet, Promise, Symbol,
  Proxy, Reflect, Uint8Array, Int32Array, ArrayBuffer, DataView,
  encodeURIComponent, decodeURIComponent, encodeURI, decodeURI, parseInt, parseFloat, isNaN, isFinite,
};
ctx.window = ctx; ctx.self = ctx; ctx.globalThis = ctx; ctx.top = ctx; ctx.parent = ctx;
"""


_WEB_TABLE_RE = re.compile(
    r"""\bg\.d\s*=\s*(?P<table>(?P<quote>["'])(?:\\.|(?!(?P=quote))[^\\\r\n])*(?P=quote))"""
    r"""\s*\.split\(\s*(?P<separator>["'][^"']+["'])\s*\)"""
)
_JS_NAME = r"[A-Za-z_$][A-Za-z0-9_$]*"


def _web_string_table(js: str) -> list[str] | None:
    match = _WEB_TABLE_RE.search(js)
    if match:
        try:
            return ast.literal_eval(match["table"]).split(ast.literal_eval(match["separator"]))
        except (SyntaxError, ValueError):
            pass
    return None


def _extract_web_cipher_ops(js: str, table: list[str]) -> list[dict[str, Any]] | None:
    """Recover array operations from the Web player's string-table references."""
    if not {"split", "join", ""}.issubset(table):
        return None
    for methods in _CIPHER_OBJ_RE.finditer(js):
        kinds = {}
        for name, body in re.findall(r"([\w$]+)\s*:\s*function\([^)]*\)\s*\{([^}]+)\}", methods[0]):
            properties = set(re.findall(r"\.([A-Za-z]+)\s*\(", body))
            properties.update(table[int(i)] for i in re.findall(r"g\.d\[(\d+)\]", body) if int(i) < len(table))
            if "reverse" in properties:
                kinds[name] = "reverse"
            elif "splice" in properties and re.search(r"\(\s*0\s*,", body):
                kinds[name] = "splice"
            elif "length" in properties and re.search(r"\[0\]\s*=", body):
                kinds[name] = "swap"
        if len(kinds) != 3:
            continue

        obj = re.escape(methods[1])
        block = re.search(
            rf"(?P<array>{_JS_NAME})\s*=\s*{_JS_NAME}\[g\.d\[(?P<key>{_JS_NAME})\s*\^\s*(?P<split>\d+)\]\]"
            r"\(g\.d\[(?P=key)\s*\^\s*(?P<delimiter>\d+)\]\)\s*[,;]\s*"
            rf"(?P<calls>(?:{obj}\[g\.d\[(?P=key)\s*\^\s*\d+\]\]"
            r"\(\s*(?P=array)(?:\s*,\s*[^)]+)?\)\s*[,;]\s*)+)"
            rf"(?:{_JS_NAME}\s*=\s*)?(?P=array)\[g\.d\[(?P=key)\s*\^\s*(?P<join>\d+)\]\]"
            r"\(g\.d\[(?P=key)\s*\^\s*(?P=delimiter)\]\)",
            js,
        )
        if not block:
            continue
        key = int(block["split"]) ^ table.index("split")
        if (int(block["join"]) ^ key, int(block["delimiter"]) ^ key) != (table.index("join"), table.index("")):
            continue
        calls = re.findall(rf"{obj}\[g\.d\[{_JS_NAME}\s*\^\s*(\d+)\]\]\([^,)]*(?:,\s*([^)]+))?\)", block["calls"])
        ops = []
        for prop, arg in calls:
            index = int(prop) ^ key
            kind = kinds.get(table[index]) if index < len(table) else None
            if kind == "reverse":
                ops.append({"op": "reverse"})
                continue
            variable = re.fullmatch(rf"{re.escape(block['key'])}\s*\^\s*(\d+)", arg.strip())
            if variable:
                value = int(variable[1]) ^ key
            elif arg.strip().isdecimal():
                value = int(arg)
            else:
                break
            if kind == "swap":
                ops.append({"op": "swap", "i": 0, "j": value})
            elif kind == "splice":
                ops.append({"op": "splice", "n": value})
        if ops and len(ops) == len(calls):
            return ops
    return None


def _find_n_transform_call(js: str, table: list[str], table_name: str) -> tuple[str, int, int] | None:
    """Find the player function that supplies the URL's n value."""
    if not {"n", "set"}.issubset(table):
        return None
    table_expr = re.escape(table_name)
    callsite = re.compile(
        rf"(?:(?:var|let|const)\s+)?(?P<result>{_JS_NAME})\s*=\s*"
        rf"(?P<fn>{_JS_NAME})\(\s*(?P<first>[^,()]+)\s*,\s*(?P<second>[^,()]+)\s*,\s*{_JS_NAME}\s*\)\s*;\s*"
        rf"{_JS_NAME}\[{table_expr}\[(?P<key>{_JS_NAME})\s*\^\s*(?P<setter>\d+)\]\]"
        rf"\(\s*{table_expr}\[(?P=key)\s*\^\s*(?P<parameter>\d+)\]\s*,\s*(?P=result)\s*\)",
    )
    set_idx = table.index("set")
    n_idx = table.index("n")

    def _eval_arg(expr: str, key_name: str, key_val: int) -> int | None:
        raw = expr.strip()
        if raw.isdecimal():
            return int(raw)
        xm = re.fullmatch(rf"{re.escape(key_name)}\s*\^\s*(\d+)", raw)
        if xm:
            return int(xm.group(1)) ^ key_val
        return None

    hooks = set()
    for match in callsite.finditer(js):
        key_val = int(match["parameter"]) ^ n_idx
        if (int(match["setter"]) ^ key_val) != set_idx:
            continue
        first_val = _eval_arg(match["first"], match["key"], key_val)
        second_val = _eval_arg(match["second"], match["key"], key_val)
        if first_val is not None and second_val is not None:
            hooks.add((match["fn"], first_val, second_val))
    return hooks.pop() if len(hooks) == 1 else None


def _extract_web_n_bundle(js: str, table: list[str]) -> str | None:
    end = re.search(r"\}\)\(_yt_player\);?\s*$", js)
    if not end:
        return None
    n_call = _find_n_transform_call(js, table, "g.d")
    if not n_call:
        return None
    function, first, second = n_call
    export = f";g.__aytubeSolveN = (value) => {function}({first}, {second}, value);"
    return js[:end.start()] + export + js[end.start():] + "\nfunction __solveN(n) { return _yt_player.__aytubeSolveN(n); }"


def _extract_web_cipher_ops_via_vm(js: str) -> list[dict[str, Any]] | None:
    """
    Extract pure-Python cipher operations (swap/splice/reverse) from modern
    _yt_player base.js by resolving g.d and the 3-method cipher object in a
    minimal Node vm sandbox once, then caching in Python.
    """
    node_bin = _node_binary()
    if not node_bin:
        return None

    ta_m = re.search(
        r'var\s+([A-Za-z0-9_$]+)\s*=\s*\{'
        r'([A-Za-z0-9_$]+):function\([^)]*\)\{([^}]+)\},\s*'
        r'([A-Za-z0-9_$]+):function\([^)]*\)\{([^}]+)\},\s*'
        r'([A-Za-z0-9_$]+):function\([^)]*\)\{([^}]+)\}\s*\}\s*;',
        js,
    )
    if not ta_m:
        return None

    cr_name = ta_m.group(1)
    method_kinds: dict[str, str] = {}
    for idx in (2, 4, 6):
        m_name = ta_m.group(idx)
        m_body = ta_m.group(idx + 1)
        if "a[0]=a[b%" in m_body or "a[0]=" in m_body:
            method_kinds[m_name] = "swap"
        elif "(0,b)" in m_body:
            method_kinds[m_name] = "splice"
        else:
            method_kinds[m_name] = "reverse"

    # Find cipher function calling Cr[g.d[e^...]]
    fn_pat = (
        r'(?:var\s+)?([A-Za-z0-9_$]+)=function\(a,b,c\)\{'
        r'var\s+([A-Za-z0-9_$]+)=b\^a;.*?'
        r'(?:let|var)\s+([A-Za-z0-9_$]+)=c\[g\.d\[\2\^(\d+)\]\]\(g\.d\[\2\^(\d+)\]\);'
        r'((?:' + re.escape(cr_name) + r'\[g\.d\[\2\^\d+\]\]\([^)]+\);?)+)'
    )
    fn_m = re.search(fn_pat, js, re.DOTALL)
    if not fn_m:
        return None

    split_xor = int(fn_m.group(4))
    calls_str = fn_m.group(6)
    call_items = re.findall(
        re.escape(cr_name) + r'\[g\.d\[[A-Za-z0-9_$]+\^(\d+)\]\]\([^,]+,\s*([^)]+)\)',
        calls_str,
    )
    if not call_items:
        return None

    # Inject hook right after var Cr={...};
    pos = ta_m.end()
    patched = js[:pos] + ";g.__ay_d=g.d;" + js[pos:]

    js_tmp = None
    try:
        fd, js_tmp = tempfile.mkstemp(suffix=".js", prefix="ay_base_")
        with os.fdopen(fd, "w", encoding="utf-8") as fp:
            fp.write(patched)

        script = (
            _VM_SHIM_HEADER
            + f"const code = fs.readFileSync({json.dumps(js_tmp)}, 'utf8');\n"
            + "try { vm.runInNewContext(code, ctx, {timeout: 4000}); } catch(e) {}\n"
            + "const d = ctx._yt_player && ctx._yt_player.__ay_d;\n"
            + "if (!d) process.exit(1);\n"
            + "process.stdout.write(JSON.stringify(d));\n"
        )
        proc = subprocess.run([node_bin, "-e", script], capture_output=True, text=True, timeout=10)
        if proc.returncode != 0 or not proc.stdout:
            return None
        d_table = json.loads(proc.stdout)
        if "split" not in d_table:
            return None
        e_val = split_xor ^ d_table.index("split")

        ops: list[dict[str, Any]] = []
        for prop_xor_s, arg_expr in call_items:
            prop_name = d_table[int(prop_xor_s) ^ e_val]
            kind = method_kinds.get(prop_name)
            arg_expr = arg_expr.strip()
            if "^" in arg_expr:
                arg_val = int(arg_expr.split("^", 1)[1]) ^ e_val
            else:
                arg_val = int(arg_expr)
            if kind == "swap":
                ops.append({"op": "swap", "i": 0, "j": arg_val})
            elif kind == "splice":
                ops.append({"op": "splice", "n": arg_val})
            elif kind == "reverse":
                ops.append({"op": "reverse"})
        return ops or None
    except Exception:
        return None
    finally:
        if js_tmp:
            try:
                os.unlink(js_tmp)
            except OSError:
                pass


_RUNNER_SETUP_JS = _VM_SHIM_HEADER + """\
ctx.console = {log: noop, warn: noop, info: noop, error: noop, debug: noop};
const box = vm.createContext(ctx);
vm.runInContext(fs.readFileSync(process.argv[1], 'utf8'), box, {timeout: 4000});
function solve(input) {
  box.__aytubeInput = input;
  return vm.runInContext(`(() => {
    const sMap = Object.create(null), nMap = Object.create(null);
    for (const s of __aytubeInput.s) {
      try { sMap[s] = typeof __solveSig === 'function' ? __solveSig(s) : null; }
      catch (error) { sMap[s] = null; }
    }
    for (const n of __aytubeInput.n) {
      try { nMap[n] = typeof __solveN === 'function' ? __solveN(n) : null; }
      catch (error) { nMap[n] = null; }
    }
    return JSON.stringify({sMap, nMap});
  })()`, box, {timeout: 4000});
}
"""

_WARM_RUNNER_JS = _RUNNER_SETUP_JS + """\
const readline = require('readline');
readline.createInterface({input: process.stdin, crlfDelay: Infinity}).on('line', (line) => {
  try { process.stdout.write(solve(JSON.parse(line)) + '\\n'); }
  catch (error) { process.stdout.write(JSON.stringify({err: String(error)}) + '\\n'); }
});
"""


class _PlayerSolver:
    """Cached cipher + n-parameter solver for a specific player JS revision."""

    def __init__(self, js_code: str, aes_key: bytes | None = None):
        self.js_hash = hashlib.sha256(js_code.encode("utf-8", "replace")).hexdigest()[:16]
        self.aes_key = aes_key
        self._node = _node_binary()
        self._tv_bundle_code: str | None = None
        self._tv_bundle_path: str | None = None
        self._py_sig_fn: Callable[[str], str] | None = None

        # 1. Legacy pure-Python ops
        ops, var_name = _extract_ops(js_code)
        if ops:
            self._py_sig_fn = _build_python_cipher(ops, var_name or "decipher")
            return

        # TV player bundle (solves both sig and n)
        tv_bundle = _extract_tv_solver_bundle(js_code)
        if tv_bundle and self._node:
            self._tv_bundle_code = tv_bundle
            if self._ensure_bundle_file():
                return

        table = _web_string_table(js_code)
        web_ops = _extract_web_cipher_ops(js_code, table) if table else None
        if not web_ops and self._node:
            web_ops = _extract_web_cipher_ops_via_vm(js_code)
        if web_ops:
            self._py_sig_fn = _build_python_cipher(web_ops, "web_decipher")
        if table and self._node:
            self._tv_bundle_code = _extract_web_n_bundle(js_code, table)

    def _ensure_bundle_file(self) -> str | None:
        if not self._tv_bundle_code:
            return None
        if self._tv_bundle_path and os.path.isfile(self._tv_bundle_path):
            return self._tv_bundle_path
        bundle_hash = hashlib.sha256(self._tv_bundle_code.encode("utf-8")).hexdigest()[:16]
        bundle_file = _CACHE_DIR / f"player_solver_{bundle_hash}.js"
        temp_path = None
        try:
            if not bundle_file.is_file():
                os.makedirs(_CACHE_DIR, exist_ok=True)
                with tempfile.NamedTemporaryFile(mode="w", dir=_CACHE_DIR, encoding="utf-8", delete=False) as fp:
                    temp_path = fp.name
                    fp.write(self._tv_bundle_code)
                os.replace(temp_path, bundle_file)
                temp_path = None
            self._tv_bundle_path = str(bundle_file)
            return self._tv_bundle_path
        except OSError:
            return None
        finally:
            if temp_path:
                try:
                    Path(temp_path).unlink(missing_ok=True)
                except OSError:
                    pass

    @property
    def can_solve(self) -> bool:
        return bool(self._tv_bundle_code or self._py_sig_fn)

    def _solve_warm(self, bundle_path: str, unique_s: list[str], unique_n: list[str]) -> dict[str, Any] | None:
        global _WARM_WORKER
        assert self._node is not None
        payload = (json.dumps({"s": unique_s, "n": unique_n}) + "\n").encode("utf-8")

        with _WORKER_LOCK:
            for attempt in range(2):
                if _WARM_WORKER is not None:
                    proc, cached_path = _WARM_WORKER
                    if proc.poll() is not None or cached_path != bundle_path:
                        _stop_warm_worker()

                if _WARM_WORKER is None:
                    # Re-ensure file exists on disk before spawning
                    if not os.path.isfile(bundle_path):
                        rebuilt = self._ensure_bundle_file()
                        if not rebuilt:
                            return None
                        bundle_path = rebuilt
                    try:
                        proc = subprocess.Popen(
                            [self._node, "-e", _WARM_RUNNER_JS, bundle_path],
                            stdin=subprocess.PIPE,
                            stdout=subprocess.PIPE,
                            stderr=subprocess.DEVNULL,
                        )
                        _WARM_WORKER = (proc, bundle_path)
                    except Exception:
                        _WARM_WORKER = None
                        return None

                proc, _ = _WARM_WORKER
                try:
                    assert proc.stdin is not None and proc.stdout is not None
                    proc.stdin.write(payload)
                    proc.stdin.flush()
                    raw = proc.stdout.readline()
                    if not raw:
                        raise EOFError("Warm Node worker closed stdout")
                    out = json.loads(raw.decode("utf-8"))
                    if "err" in out:
                        raise RuntimeError(out["err"])
                    return out
                except Exception:
                    _stop_warm_worker()
                    if attempt == 0:
                        continue
                    return None
        return None

    def _solve_oneshot(self, bundle_path: str, unique_s: list[str], unique_n: list[str]) -> dict[str, Any] | None:
        if not self._node or not os.path.isfile(bundle_path):
            return None
        runner = _RUNNER_SETUP_JS + "process.stdout.write(solve(JSON.parse(fs.readFileSync(0, 'utf8'))));"
        try:
            proc = subprocess.run(
                [self._node, "-e", runner, bundle_path],
                input=json.dumps({"s": unique_s, "n": unique_n}),
                capture_output=True,
                text=True,
                timeout=15,
            )
            if proc.returncode == 0 and proc.stdout:
                return json.loads(proc.stdout)
        except Exception:
            pass
        return None

    def solve_batch(self, pairs: list[tuple[str | None, str | None]]) -> list[tuple[str | None, str | None]]:
        """Solve a list of (sig, n) tuples in a single pass."""
        if not pairs:
            return []

        if self._tv_bundle_code and self._node:
            bundle_path = self._ensure_bundle_file()
            if bundle_path:
                unique_s = sorted({s for s, _ in pairs if s})
                unique_n = sorted({n for _, n in pairs if n})
                out = self._solve_warm(bundle_path, unique_s, unique_n)
                if out is None:
                    out = self._solve_oneshot(bundle_path, unique_s, unique_n)
                if out is not None:
                    s_map = out.get("sMap", {})
                    n_map = out.get("nMap", {})
                    if self._py_sig_fn:
                        for sig in unique_s:
                            if not s_map.get(sig):
                                s_map[sig] = self._py_sig_fn(sig)
                    return [(s_map.get(s), n_map.get(n)) for s, n in pairs]

        if self._py_sig_fn:
            return [
                (self._py_sig_fn(s) if s else None, n)
                for s, n in pairs
            ]

        return [(None, n) for _, n in pairs]

    def solve_sig(self, sig: str) -> str:
        b64_res = _try_base64_sig(sig)
        if b64_res and b64_res.startswith("AE"):
            return b64_res
        res_s, _ = self.solve_batch([(sig, None)])[0]
        if res_s:
            return res_s
        if b64_res:
            return b64_res
        raise RuntimeError("Could not decipher signature with current player cipher.")

    def solve_n(self, n_val: str) -> str:
        _, res_n = self.solve_batch([(None, n_val)])[0]
        return res_n or n_val


def _get_solver(js_code: str, aes_key: bytes | None = None) -> _PlayerSolver:
    h = hashlib.sha256(js_code.encode("utf-8", "replace")).hexdigest()[:16]
    solver = _SOLVER_MEM_CACHE.get(h)
    if solver is None:
        solver = _PlayerSolver(js_code, aes_key=aes_key)
        if solver.can_solve:
            _SOLVER_MEM_CACHE[h] = solver
    return solver


def solve_formats(all_formats: list[dict], js_code: str | None, aes_key: bytes | None = None) -> list[dict]:
    """
    Resolve all signatureCipher and n-parameter throttled URLs in a single batch.
    Modifies format dicts in place (setting ``fmt['url']``) and returns ``all_formats``.
    """
    solver = _get_solver(js_code, aes_key=aes_key) if js_code else None

    parsed_entries: list[tuple[dict, str, str, str, str]] = []
    pairs: list[tuple[str | None, str | None]] = []

    for fmt in all_formats:
        raw_cipher = fmt.get("signatureCipher") or fmt.get("cipher")
        if raw_cipher:
            parts = decode_signature_cipher(raw_cipher)
            base_url = parts.get("url", "")
            s_val = parts.get("s", "") or None
            sp = parts.get("sp", "sig") or "sig"
        else:
            base_url = fmt.get("url", "")
            s_val = fmt.get("s") or None
            sp = fmt.get("sp", "sig") or "sig"

        n_val = None
        if base_url:
            q = urllib.parse.parse_qs(urllib.parse.urlparse(base_url).query)
            n_val = q.get("n", [None])[0]

        parsed_entries.append((fmt, base_url, sp, s_val or "", n_val or ""))
        if s_val or n_val:
            pairs.append((s_val, n_val))

    solved_map: dict[tuple[str, str], tuple[str | None, str | None]] = {}
    if solver and solver.can_solve and pairs:
        solved_list = solver.solve_batch(pairs)
        for pair, solved in zip(pairs, solved_list):
            solved_map[(pair[0] or "", pair[1] or "")] = solved

    for fmt, base_url, sp, s_val, n_val in parsed_entries:
        if not base_url:
            continue
        solved_s, solved_n = solved_map.get((s_val, n_val), (None, None))
        if s_val and not solved_s:
            fmt.pop("url", None)
            continue
        url = base_url
        if solved_n and solved_n != n_val:
            encoded_n = urllib.parse.quote(solved_n, safe="")
            if re.search(r"([?&])n=[^&]+", url):
                url = re.sub(r"([?&])n=[^&]+", rf"\g<1>n={encoded_n}", url)
            else:
                sep = "&" if "?" in url else "?"
                url = f"{url}{sep}n={encoded_n}"
        if s_val:
            sep = "&" if "?" in url else "?"
            url = f"{url}{sep}{sp}={urllib.parse.quote(solved_s, safe='')}"
        fmt["url"] = url
        fmt.pop("signatureCipher", None)
        fmt.pop("cipher", None)
        fmt.pop("s", None)
        fmt.pop("sp", None)

    return all_formats


def extract_key(js: str = "", html: str | None = None) -> bytes | None:
    """Extract onesie_hot_config 16-byte AES clientKey from HTML."""
    if not html:
        return None
    patterns = [
        r'"onesie_hot_config"\s*:\s*\{[^}]*"clientKey"\s*:\s*"([^"]+)"',
        r'"onesieHotConfig"\s*:\s*\{[^}]*"clientKey"\s*:\s*"([^"]+)"',
        r'"clientKey"\s*:\s*"([A-Za-z0-9+/=]+)"',
    ]
    for p in patterns:
        m = re.search(p, html)
        if m:
            raw = _b64_decode(m.group(1))
            if raw and len(raw) == 16:
                return raw
    return None


def extract_cipher_function(js: str, aes_key: bytes | None = None) -> Callable | None:
    """Extract callable signature decipher function from player JavaScript."""
    solver = _get_solver(js, aes_key=aes_key)
    if solver.can_solve:
        return solver.solve_sig
    return None


def extract_n_function(js: str) -> Callable | None:
    """Extract n-parameter transformation function from player JavaScript."""
    solver = _get_solver(js)
    if solver._tv_bundle_code and solver._node:
        return solver.solve_n
    return None


def decipher(cipher_func: Callable, signature: str) -> str:
    """Execute cipher function on signature."""
    return cipher_func(signature)


def decipher_n(n_func: Callable | None, n_value: str) -> str:
    """Execute n-parameter deciphering on token."""
    if n_func:
        return n_func(n_value)
    return n_value
