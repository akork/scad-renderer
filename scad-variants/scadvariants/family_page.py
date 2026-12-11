"""The "versions of one model" page, served live by the gallery server.

Route: ``/family?folder=<token of the folder with the .scad files>&base=<name>``.
It lists every ``<base>_vN.scad`` of that folder, newest first, with the
contact sheet of its render, and compares two versions side by side: previews,
sizes and a line diff of the sources (fetched on demand from ``/scad``).

The page is generated per request, so it is never stale and nothing is written
next to the user's files.
"""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from typing import Any, Callable

from . import cleanup, stlinfo
from .families import Family, Member, family_by_base
from .gallery import _CSS, _e, _href, _ru

_EXTRA_CSS = r"""
.family-card .variant-head { display: flex; justify-content: space-between; align-items: baseline; gap: 10px; }
.family-card .fname { color: var(--muted); font-size: 12px; font-weight: 500; word-break: break-all; }
.family-card .no-render { display: flex; align-items: center; justify-content: center; aspect-ratio: 4 / 3;
  background: #f1f5f9; color: var(--muted); font-size: 13px; }
.family-card.latest { border-color: var(--accent); }
.family-card.sel-a { outline: 3px solid #2563eb; outline-offset: -3px; }
.family-card.sel-b { outline: 3px solid #d97706; outline-offset: -3px; }
.family-card.sel-a.sel-b { outline: 3px solid #7c3aed; }
.pick { border: 1px solid var(--line); background: #fff; color: #334155; border-radius: 8px;
  padding: 3px 10px; font: inherit; font-size: 12px; font-weight: 700; cursor: pointer; }
.pick:hover { border-color: var(--accent); color: var(--accent); }
.pick.on[data-pick="a"] { background: #2563eb; border-color: #2563eb; color: #fff; }
.pick.on[data-pick="b"] { background: #d97706; border-color: #d97706; color: #fff; }
.mini-link { border: 1px solid var(--accent-soft); background: var(--accent-soft); color: var(--accent-dark);
  border-radius: 8px; padding: 3px 10px; font-size: 12px; font-weight: 700; }
.mini-link:hover { text-decoration: none; border-color: var(--accent); }
#compare { margin-top: 22px; background: var(--panel); border: 1px solid var(--line); border-radius: 16px; padding: 18px 20px; }
#compare[hidden] { display: none; }
#compare h2 { margin: 0 0 12px; font-size: 18px; }
.cmp-images { display: grid; grid-template-columns: 1fr 1fr; gap: 16px; }
.cmp-images figure { margin: 0; }
.cmp-images figcaption { font-weight: 700; margin-bottom: 6px; }
.cmp-images figcaption.a { color: #2563eb; }
.cmp-images figcaption.b { color: #d97706; }
.cmp-images img { width: 100%; display: block; border: 1px solid var(--line); border-radius: 12px; background: #f1f5f9; }
.cmp-images .no-render { display: flex; align-items: center; justify-content: center; aspect-ratio: 4 / 3;
  border: 1px dashed var(--line); border-radius: 12px; color: var(--muted); }
table.cmp { border-collapse: collapse; width: 100%; margin-top: 14px; font-size: 13px; }
table.cmp th, table.cmp td { text-align: left; padding: 6px 10px; border-bottom: 1px solid var(--line); }
table.cmp th { color: var(--muted); font-weight: 600; width: 16%; }
#diff-box { margin-top: 14px; }
#diff-box summary { cursor: pointer; font-weight: 700; }
#diff-view { margin-top: 10px; max-height: 520px; overflow: auto; border: 1px solid var(--line); border-radius: 10px;
  font: 12px/1.45 Consolas, "Cascadia Mono", monospace; background: #fff; }
#diff-view div { white-space: pre; padding: 0 10px; }
#diff-view .add { background: #dcfce7; color: #14532d; }
#diff-view .del { background: #fee2e2; color: #7f1d1d; }
#diff-view .gap { background: #f1f5f9; color: var(--muted); font-style: italic; }
@media (max-width: 760px) { .cmp-images { grid-template-columns: 1fr; } }
"""

_JS = r"""
(function () {
  "use strict";
  const data = JSON.parse(document.getElementById("family-data").textContent);
  const members = data.members;
  const panel = document.getElementById("compare");
  const picked = { a: null, b: null };

  function ru(value, digits) {
    return value.toLocaleString("ru-RU", { maximumFractionDigits: digits, useGrouping: false });
  }
  function signed(value, digits, unit) {
    if (Math.abs(value) < Math.pow(10, -digits) / 2) return "0";
    return (value > 0 ? "+" : "−") + ru(Math.abs(value), digits) + (unit ? " " + unit : "");
  }

  // Line diff with the unchanged prefix/suffix trimmed first.  Returns null if
  // the changed middle is too large for the quadratic table.
  function diffLines(a, b) {
    const n = a.length, m = b.length;
    let s = 0;
    while (s < n && s < m && a[s] === b[s]) s++;
    let e = 0;
    while (e < n - s && e < m - s && a[n - 1 - e] === b[m - 1 - e]) e++;
    const A = a.slice(s, n - e), B = b.slice(s, m - e);
    const N = A.length, M = B.length;
    if (N * M > 4000000) return null;
    const table = new Array(N + 1);
    for (let i = 0; i <= N; i++) table[i] = new Uint32Array(M + 1);
    for (let i = N - 1; i >= 0; i--) {
      for (let j = M - 1; j >= 0; j--) {
        table[i][j] = A[i] === B[j] ? table[i + 1][j + 1] + 1 : Math.max(table[i + 1][j], table[i][j + 1]);
      }
    }
    const out = [];
    for (let k = 0; k < s; k++) out.push([" ", a[k]]);
    let i = 0, j = 0;
    while (i < N && j < M) {
      if (A[i] === B[j]) { out.push([" ", A[i]]); i++; j++; }
      else if (table[i + 1][j] >= table[i][j + 1]) { out.push(["-", A[i]]); i++; }
      else { out.push(["+", B[j]]); j++; }
    }
    while (i < N) out.push(["-", A[i++]]);
    while (j < M) out.push(["+", B[j++]]);
    for (let k = n - e; k < n; k++) out.push([" ", a[k]]);
    return out;
  }

  // Keep three lines of context around every change.
  function visibleRows(rows) {
    const keep = new Array(rows.length).fill(false);
    rows.forEach(function (row, index) {
      if (row[0] === " ") return;
      for (let k = Math.max(0, index - 3); k <= Math.min(rows.length - 1, index + 3); k++) keep[k] = true;
    });
    const result = [];
    let skipped = 0;
    rows.forEach(function (row, index) {
      if (keep[index]) {
        if (skipped) { result.push(["~", "… " + skipped + " строк без изменений …"]); skipped = 0; }
        result.push(row);
      } else {
        skipped++;
      }
    });
    if (skipped) result.push(["~", "… " + skipped + " строк без изменений …"]);
    return result;
  }

  function sourceUrl(member) {
    return "/scad?folder=" + encodeURIComponent(data.folder) + "&name=" + encodeURIComponent(member.name);
  }

  function loadDiff(a, b, box, view) {
    view.textContent = "Загрузка…";
    Promise.all([a, b].map(function (m) {
      return fetch(sourceUrl(m)).then(function (r) {
        if (!r.ok) throw new Error(m.name + ": " + r.status);
        return r.text();
      });
    })).then(function (texts) {
      const rows = diffLines(texts[0].split(/\r?\n/), texts[1].split(/\r?\n/));
      view.textContent = "";
      if (rows === null) { view.textContent = "Файлы слишком сильно различаются для построчного сравнения."; return; }
      if (!rows.some(function (r) { return r[0] !== " "; })) { view.textContent = "Исходники совпадают."; return; }
      visibleRows(rows).forEach(function (row) {
        const line = document.createElement("div");
        line.className = row[0] === "+" ? "add" : row[0] === "-" ? "del" : row[0] === "~" ? "gap" : "";
        line.textContent = (row[0] === "~" ? "" : row[0] + " ") + row[1];
        view.appendChild(line);
      });
    }).catch(function (error) {
      view.textContent = "Не удалось загрузить исходники: " + error.message;
    });
  }

  function cell(text) {
    const td = document.createElement("td");
    td.textContent = text;
    return td;
  }
  function row(title, a, b, change) {
    const tr = document.createElement("tr");
    const th = document.createElement("th");
    th.textContent = title;
    tr.appendChild(th);
    tr.appendChild(cell(a));
    tr.appendChild(cell(b));
    tr.appendChild(cell(change || ""));
    return tr;
  }
  function dimsText(m) { return m.dims ? m.dims.map(function (v) { return ru(v, 1); }).join(" × ") + " мм" : "—"; }
  function dimsChange(a, b) {
    if (!a.dims || !b.dims) return "";
    const axes = ["X", "Y", "Z"];
    return axes.map(function (axis, i) { return "Δ" + axis + " " + signed(b.dims[i] - a.dims[i], 1); }).join(" · ");
  }
  function volumeText(m) {
    if (!m.volume) return "—";
    return m.volume < 1000 ? ru(m.volume, 0) + " мм³" : ru(m.volume / 1000, m.volume < 100000 ? 1 : 0) + " см³";
  }
  function volumeChange(a, b) {
    if (!a.volume || !b.volume) return "";
    return signed((b.volume - a.volume) / a.volume * 100, 1, "%");
  }

  function figure(letter, member) {
    const fig = document.createElement("figure");
    const caption = document.createElement("figcaption");
    caption.className = letter;
    caption.textContent = letter.toUpperCase() + " · " + member.label + " · " + member.name;
    fig.appendChild(caption);
    if (member.contact) {
      const link = document.createElement("a");
      link.href = member.gallery || member.contact;
      const img = document.createElement("img");
      img.src = member.contact;
      img.alt = member.name;
      link.appendChild(img);
      fig.appendChild(link);
    } else {
      const empty = document.createElement("div");
      empty.className = "no-render";
      empty.textContent = member.status === "cleaned" ? "превью удалено очисткой" : "нет рендера";
      fig.appendChild(empty);
    }
    return fig;
  }

  function renderCompare() {
    document.querySelectorAll(".family-card").forEach(function (card) {
      const index = Number(card.dataset.index);
      card.classList.toggle("sel-a", picked.a === index);
      card.classList.toggle("sel-b", picked.b === index);
      card.querySelectorAll(".pick").forEach(function (button) {
        button.classList.toggle("on", picked[button.dataset.pick] === index);
      });
    });
    if (picked.a === null || picked.b === null || picked.a === picked.b) {
      panel.hidden = true;
      return;
    }
    const a = members[picked.a], b = members[picked.b];
    panel.hidden = false;
    panel.textContent = "";
    const title = document.createElement("h2");
    title.textContent = "Сравнение: " + a.label + " и " + b.label;
    panel.appendChild(title);
    const images = document.createElement("div");
    images.className = "cmp-images";
    images.appendChild(figure("a", a));
    images.appendChild(figure("b", b));
    panel.appendChild(images);

    const table = document.createElement("table");
    table.className = "cmp";
    const head = document.createElement("tr");
    ["", "A · " + a.label, "B · " + b.label, "Разница"].forEach(function (text) {
      const th = document.createElement("th");
      th.textContent = text;
      head.appendChild(th);
    });
    table.appendChild(head);
    table.appendChild(row("Файл", a.name, b.name));
    table.appendChild(row("Изменён", a.mtime, b.mtime));
    table.appendChild(row("Вариантов", a.variants ? String(a.variants) : "—", b.variants ? String(b.variants) : "—",
      a.variants && b.variants ? signed(b.variants - a.variants, 0) : ""));
    table.appendChild(row("Габариты", dimsText(a), dimsText(b), dimsChange(a, b)));
    table.appendChild(row("Объём", volumeText(a), volumeText(b), volumeChange(a, b)));
    panel.appendChild(table);

    const box = document.createElement("details");
    box.id = "diff-box";
    const summary = document.createElement("summary");
    summary.textContent = "Изменения в коде (A → B)";
    const view = document.createElement("div");
    view.id = "diff-view";
    box.appendChild(summary);
    box.appendChild(view);
    box.addEventListener("toggle", function () { if (box.open && !view.textContent) loadDiff(a, b, box, view); });
    panel.appendChild(box);
  }

  document.querySelectorAll(".pick").forEach(function (button) {
    button.addEventListener("click", function () {
      const index = Number(button.closest(".family-card").dataset.index);
      const side = button.dataset.pick;
      picked[side] = picked[side] === index ? null : index;
      renderCompare();
    });
  });
  if (members.length > 1) { picked.a = 1; picked.b = 0; }
  renderCompare();
})();
"""


def _variant_with_sizes(manifest: dict[str, Any]) -> dict[str, Any] | None:
    variants = [v for v in manifest.get("variants") or [] if isinstance(v, dict)]
    with_sizes = [v for v in variants if v.get("dims_mm")]
    return with_sizes[0] if with_sizes else None


def _describe(member: Member, folder: Path, token_for: Callable[[Path], str]) -> dict[str, Any]:
    render_dir = folder / f"{member.path.stem}_renders"
    try:
        manifest = json.loads((render_dir / "manifest.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        manifest = {}
    if not isinstance(manifest, dict):
        manifest = {}
    contact = render_dir / "contact.png"
    gallery = render_dir / "index.html"
    base_url = f"/r/{token_for(render_dir)}/" if render_dir.is_dir() else ""
    sized = _variant_with_sizes(manifest)
    dims = sized.get("dims_mm") if sized else None
    volume = sized.get("volume_mm3") if sized else None
    status = str(manifest.get("status") or "")
    if not render_dir.is_dir() or not manifest:
        status = "none"
    cleaned = status != "none" and not contact.is_file() and cleanup.is_cleaned(render_dir, member.path)
    if cleaned:
        status = "cleaned"
    disk = cleanup.dir_bytes(render_dir) if render_dir.is_dir() else 0
    try:
        stamp = datetime.fromtimestamp(member.mtime).strftime("%d.%m.%Y %H:%M")
    except (OSError, OverflowError, ValueError):
        stamp = ""
    return {
        "name": member.path.name,
        "stem": member.path.stem,
        "label": member.label,
        "version": member.version,
        "mtime": stamp,
        "status": status,
        "cleaned_on": cleanup.cleaned_on(render_dir) if cleaned else "",
        "bytes": disk,
        "disk": cleanup.format_bytes(disk) if disk else "",
        "contact": base_url + "contact.png" if contact.is_file() else "",
        "gallery": base_url + "index.html" if gallery.is_file() else "",
        "variants": len([v for v in manifest.get("variants") or [] if isinstance(v, dict) and not v.get("alias_of")]),
        "dims": [float(x) for x in dims] if isinstance(dims, list) and len(dims) == 3 else None,
        "volume": float(volume) if isinstance(volume, (int, float)) else None,
        "chips": stlinfo.chips(sized)[:2] if sized else [],
    }


def _status_chip(info: dict[str, Any]) -> str:
    status = info["status"]
    if status == "none":
        return '<span class="chip">нет рендера</span>'
    if status == "cleaned":
        text = f"превью удалены {info['cleaned_on']}" if info["cleaned_on"] else "превью удалены очисткой"
        return f'<span class="chip">{_e(text)}</span>'
    label = {"ok": "готово", "partial": "частично", "error": "ошибка"}.get(status, status or "готово")
    css = status if status in {"ok", "partial", "error"} else "ok"
    return f'<span class="badge {css}">{_e(label)}</span>'


def _card(index: int, info: dict[str, Any], latest: bool) -> str:
    if info["contact"]:
        href = info["gallery"] or info["contact"]
        thumb = (
            f'<a class="thumb" href="{_href(href)}">'
            f'<img src="{_href(info["contact"])}" alt="{_e(info["name"])}" loading="lazy"></a>'
        )
    else:
        text = "превью удалено очисткой" if info["status"] == "cleaned" else "нет рендера"
        thumb = f'<div class="no-render">{text}</div>'
    chips = "".join(f'<span class="chip">{_e(c)}</span>' for c in info["chips"])
    if info["disk"]:
        chips += f'<span class="chip">на диске {_e(info["disk"])}</span>'
    if info["variants"]:
        chips = f'<span class="chip">вариантов: {info["variants"]}</span>' + chips
    open_link = (
        f'<a class="mini-link" href="{_href(info["gallery"])}">Галерея</a>' if info["gallery"] else ""
    )
    return (
        f'<article class="card variant-card family-card{" latest" if latest else ""}" data-index="{index}">'
        f'<div class="variant-head"><p class="label">{_e(info["label"])}'
        f'{" · последняя" if latest else ""}</p>'
        f'<span class="fname">{_e(info["name"])}</span></div>'
        f"{thumb}"
        f'<div class="body"><div class="meta-row">{_status_chip(info)}{chips}</div>'
        f'<div class="stamp">изменён {_e(info["mtime"])}</div>'
        f'<div class="meta-row">{open_link}'
        f'<button type="button" class="pick" data-pick="a" title="Сравнить: версия A">A</button>'
        f'<button type="button" class="pick" data-pick="b" title="Сравнить: версия B">B</button>'
        f"</div></div></article>"
    )


def render_page(folder: Path, base: str, token_for: Callable[[Path], str]) -> str | None:
    """HTML for the family ``base`` in ``folder``; ``None`` if there is no such model."""
    family: Family | None = family_by_base(folder, base)
    if family is None:
        return None
    infos = [_describe(member, folder, token_for) for member in family.members]
    cards = "".join(_card(i, info, i == 0) for i, info in enumerate(infos))
    payload = json.dumps(
        {"folder": token_for(folder), "base": family.base, "members": infos},
        ensure_ascii=False,
    ).replace("<", "\\u003c")
    count = _ru(len(infos), "версия", "версии", "версий")
    total = sum(info["bytes"] for info in infos)
    if total:
        count += f" · рендеры занимают {cleanup.format_bytes(total)}"
    title = f"{family.base} — версии"
    return f"""<!doctype html>
<html lang="ru">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{_e(title)}</title>
<style>{_CSS}{_EXTRA_CSS}</style>
</head>
<body>
<div class="wrap">
<div class="toolbar">
  <div class="crumbs">Версии модели</div>
  <div><button class="btn" style="border-color:#cbd5e1;color:#334155;background:#fff" onclick="location.reload()">Обновить</button></div>
</div>
<header class="source-head">
  <h1>{_e(family.base)}</h1>
  <div class="sub">{_e(count)} · {_e(str(folder))}</div>
  <div class="meta-row"><span class="chip">A и B — выберите две версии, чтобы сравнить превью, размеры и код</span></div>
</header>
<section id="compare" hidden></section>
<section class="project" style="margin-top:26px">
  <div class="grid" id="family-grid">{cards}</div>
</section>
<div class="footer">Сгенерировано scad-variants.</div>
</div>
<script type="application/json" id="family-data">{payload}</script>
<script>{_JS}</script>
</body>
</html>
"""
