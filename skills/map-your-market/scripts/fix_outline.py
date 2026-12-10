#!/usr/bin/env python3
"""Run after recalc.py, as the last step. LibreOffice changes two things when it saves the workbook:

1. It drops <outlinePr summaryBelow="0"/>, which moves the group +/- buttons below each group.
   This puts the setting back in every sheet that has row outlines.
2. It turns every internal link (to a sheet in the same workbook) into an external link to the file
   name it had on disk while recalculating (Target="work.xlsx"). Once the file is downloaded or renamed,
   clicking a link opens nothing or the wrong place. This rewrites every link to the internal form
   (<hyperlink ref location display/> with no relationship), drops the stale relationships, puts back
   spaces LibreOffice wrote as %20 in sheet names, and checks that every link names a sheet that exists.

Edits the XML directly so the recalculated values stay in the file.
usage: fix_outline.py <file.xlsx> --run <run> --lang kr

With --run it also prints, at the very end, the reply that goes with this file (say.py vol_ask for the file built
before the volume lookup, say.py deliver for the final file): the reply is that file plus that text, nothing else.
"""
import html, os, re, shutil, sys, tempfile, zipfile
from urllib.parse import unquote

path = sys.argv[1]
RUN = sys.argv[sys.argv.index("--run") + 1] if "--run" in sys.argv else None
LANG = sys.argv[sys.argv.index("--lang") + 1] if "--lang" in sys.argv else "kr"
REL_HYPER = "http://schemas.openxmlformats.org/officeDocument/2006/relationships/hyperlink"

with zipfile.ZipFile(path) as z:
    files = {i.filename: z.read(i.filename) for i in z.infolist()}
    infos = z.infolist()

wb_xml = files["xl/workbook.xml"].decode("utf-8")
sheet_names = [html.unescape(n) for n in re.findall(r'<sheet\b[^>]*\bname="([^"]*)"', wb_xml)]


def rels_of(sheet_file):
    return "xl/worksheets/_rels/" + os.path.basename(sheet_file) + ".rels"


def rel_targets(rels):
    out = {}
    for m in re.finditer(r"<Relationship\b[^>]*/>", rels):
        tag = m.group(0)
        rid = re.search(r'\bId="([^"]*)"', tag)
        typ = re.search(r'\bType="([^"]*)"', tag)
        tgt = re.search(r'\bTarget="([^"]*)"', tag)
        if rid and typ:
            out[rid.group(1)] = (typ.group(1), html.unescape(tgt.group(1)) if tgt else "", tag)
    return out


def sheet_of(location):
    loc = location.lstrip("#")
    m = re.match(r"^'((?:[^']|'')*)'!", loc) or re.match(r"^([^!]*)!", loc)
    return m.group(1).replace("''", "'") if m else None


outlined = links_fixed = 0
bad = []
for name in list(files):
    if not re.match(r"xl/worksheets/sheet\d+\.xml$", name):
        continue
    s = files[name].decode("utf-8")

    # 1. outline buttons above groups
    if re.search(r'outlineLevelRow="[1-9]"', s):
        s = re.sub(r"<outlinePr[^>]*/>", "", s)
        if re.search(r"<sheetPr[^>]*/>", s):
            s = re.sub(r"<sheetPr([^>]*)/>", r'<sheetPr\1><outlinePr summaryBelow="0" summaryRight="1"/></sheetPr>', s, 1)
        elif "<sheetPr" in s:
            # outlinePr must come after tabColor and before pageSetUpPr
            s = re.sub(r"(<sheetPr[^>]*>(?:<tabColor[^>]*/>)?)", r'\1<outlinePr summaryBelow="0" summaryRight="1"/>', s, 1)
        else:
            s = re.sub(r"(<worksheet[^>]*>)", r'\1<sheetPr><outlinePr summaryBelow="0" summaryRight="1"/></sheetPr>', s, 1)
        outlined += 1

    # 2. internal links
    rp = rels_of(name)
    rels = files[rp].decode("utf-8") if rp in files else ""
    targets = rel_targets(rels)
    drop = set()

    def fix(m):
        global links_fixed
        tag = m.group(0)
        ref = re.search(r'\bref="([^"]*)"', tag).group(1)
        rid = re.search(r'\br:id="([^"]*)"', tag)
        loc = re.search(r'\blocation="([^"]*)"', tag)
        disp = re.search(r'\bdisplay="([^"]*)"', tag)
        location = html.unescape(loc.group(1)) if loc else None
        if not location and rid and rid.group(1) in targets and targets[rid.group(1)][1].startswith("#"):
            location = targets[rid.group(1)][1][1:]  # openpyxl-style "#'Sheet'!A1" external target
        if not location:
            return tag  # a real web/file link: leave it alone
        target = sheet_of(location)
        if target not in sheet_names and unquote(target) in sheet_names:
            # LibreOffice writes spaces in sheet names as %20, which no viewer resolves
            location = location.replace(target.replace("'", "''"), unquote(target).replace("'", "''"), 1)
            target = unquote(target)
        if target not in sheet_names:
            bad.append((name, ref, location))
        if rid:
            drop.add(rid.group(1))
        links_fixed += 1
        out = f'<hyperlink ref="{ref}" location="{html.escape(location, quote=True)}"'
        if disp:
            out += f' display="{disp.group(1)}"'
        return out + "/>"

    s = re.sub(r"<hyperlink\b[^>]*/>", fix, s)
    if drop:
        for rid in drop:
            typ, _, tag = targets.get(rid, (None, None, None))
            if typ == REL_HYPER:
                rels = rels.replace(tag, "")
        files[rp] = rels.encode("utf-8")
    files[name] = s.encode("utf-8")

if bad:
    sys.exit(f"LINK CHECK FAILED (link names a sheet that does not exist): {bad[:5]}")

tmp = tempfile.mktemp(suffix=".xlsx")
with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as zout:
    for item in infos:
        zout.writestr(item, files[item.filename])
shutil.move(tmp, path)
print(f"outline buttons set above groups in {outlined} sheets | internal links fixed {links_fixed}, all point to existing sheets")

if RUN:  # the text that goes with this file, as the last thing printed before the reply is written
    import subprocess
    say = os.path.join(os.path.dirname(os.path.abspath(__file__)), "say.py")
    for stop in ("vol_ask", "deliver"):
        r = subprocess.run([sys.executable, say, stop, RUN, "--lang", LANG], capture_output=True, text=True)
        if r.stdout.startswith(("NOT A STOP", "ALREADY SAID")):
            continue
        print(f"\nPRESENT {os.path.basename(path)} with present_files and write the text below as the reply - nothing "
              f"else: no summary, no file description, no counts.")
        print(r.stdout.rstrip())
        if stop == "vol_ask":
            print("Then go straight on to the volume lookup (vol.py next) - do not wait for an answer.")
        break
