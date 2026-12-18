"""Adds the touchdown page to app.py and the top bar. Run once: python add_td_routes.py
Makes backups first (app.py.bak, common.js.bak). Safe to run twice."""
import re
import shutil
import sys

GET = '''if self.path.split("?")[0] in ("/tds", "/tdsdata", "/tdreport"):  # TD page
{i}    import tds, urllib.parse
{i}    _p = self.path.split("?")[0]
{i}    if _p == "/tds":
{i}        self.send(200, gamelines.read_static("tds.html"), "text/html; charset=utf-8")
{i}    elif _p == "/tdsdata":
{i}        _q = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
{i}        try:
{i}            self.send_json(tds.build((_q.get("kind") or ["anytime"])[0]))
{i}        except Exception as _e:
{i}            self.send_json({{"error": "Touchdown page error: " + str(_e), "rows": []}})
{i}    else:
{i}        self.send_json(tds.report())
{i}    return
'''
POST = '''if self.path.split("?")[0] in ("/tds/pull", "/tds/track", "/tds/grade"):  # TD page
{i}    import tds, json as _json
{i}    _n = int(self.headers.get("Content-Length") or 0)
{i}    _d = _json.loads(self.rfile.read(_n) or b"{{}}")
{i}    _p = self.path.split("?")[0]
{i}    try:
{i}        if _p == "/tds/pull":
{i}            self.send_json(tds.pull(_d.get("games", 1)))
{i}        elif _p == "/tds/track":
{i}            self.send_json(tds.track(_d.get("entries", [])))
{i}        else:
{i}            self.send_json(tds.grade())
{i}    except Exception as _e:
{i}        self.send_json({{"ok": False, "error": str(_e)}})
{i}    return
'''


def patch_app():
    src = open("app.py", encoding="utf-8").read()
    if "# TD page" in src:
        print("app.py already has the touchdown routes.")
        return
    shutil.copy("app.py", "app.py.bak")
    lines = src.split("\n")
    out, done = [], set()
    for ln in lines:
        out.append(ln)
        m = re.match(r"^(\s*)def (do_GET|do_POST)\(self\):\s*$", ln)
        if m and m.group(2) not in done:
            ind = m.group(1) + "    "
            block = (GET if m.group(2) == "do_GET" else POST).format(i=ind)
            out.extend(ind + b if k else ind + b for k, b in enumerate(block.rstrip("\n").split("\n")))
            done.add(m.group(2))
    if done != {"do_GET", "do_POST"}:
        shutil.copy("app.py.bak", "app.py")
        sys.exit("Could not find do_GET and do_POST in app.py. Nothing was changed.")
    open("app.py", "w", encoding="utf-8").write("\n".join(out))
    print("app.py updated.")


def patch_nav():
    src = open("common.js", encoding="utf-8").read()
    if '"/tds"' in src:
        print("The top bar already has Touchdowns.")
        return
    shutil.copy("common.js", "common.js.bak")
    lines = src.split("\n")
    for k, ln in enumerate(lines):
        if '"/alts"' in ln and "Alternates" in ln:
            lines.insert(k + 1, ln.replace("/alts", "/tds").replace("Alternates", "Touchdowns"))
            open("common.js", "w", encoding="utf-8").write("\n".join(lines))
            print("Top bar updated.")
            return
    print("Could not find the Alternates tab in common.js. Add this line next to it:")
    print('  ["/tds", "Touchdowns", ""],')


patch_app()
patch_nav()
