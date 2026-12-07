import json
import sys
import xml.etree.ElementTree as ET
from xml.sax.saxutils import escape

STYLE = """<style>
:root{--bg:#eef3fa;--ink:#1b2a4a;--mute:#6b7fa3;--wire:#c3d1e6;--a:#5277c3;--b:#7ebae4}
@media (prefers-color-scheme:dark){:root{--bg:#0f1a2e;--ink:#dce6f5;--mute:#7f93b8;--wire:#253656;--a:#7ebae4;--b:#5277c3}}
.bg{fill:var(--bg)}
text{fill:var(--ink);font:13px ui-monospace,SFMono-Regular,Menlo,Consolas,monospace}
.h{fill:var(--mute);font:12px -apple-system,"Segoe UI",Helvetica,Arial,sans-serif;letter-spacing:.02em}
.m{fill:var(--mute)}
.w{fill:none;stroke:var(--wire);stroke-width:1.2}
.p{fill:none;stroke-width:2.6;stroke-linecap:round;stroke-dasharray:7 300;stroke-dashoffset:12;animation:7.0s linear infinite backwards}
.pi{stroke:var(--b);animation-name:in}
.po{stroke:var(--a);animation-name:out}
.dot{fill:var(--bg);stroke:var(--wire);stroke-width:1.4}
.lit{fill:var(--a);opacity:0;animation:lit 7.0s ease-out infinite backwards}
.hex{fill:var(--bg);stroke:var(--a);stroke-width:2}
.ring{fill:none;stroke:var(--b);stroke-width:1.5;opacity:0;transform-origin:430px 230px;animation:ring 7.0s ease-out infinite}
.core{fill:var(--a);transform-origin:430px 230px;animation:spin 42s linear infinite}
.fl{font-size:14px;font-weight:600}
@keyframes in{0%{stroke-dashoffset:12}34%{stroke-dashoffset:-104}100%{stroke-dashoffset:-104}}
@keyframes out{0%,44%{stroke-dashoffset:12}80%{stroke-dashoffset:-104}100%{stroke-dashoffset:-104}}
@keyframes lit{0%,78%{opacity:0}82%{opacity:1}100%{opacity:0}}
@keyframes ring{0%,34%{opacity:0;transform:scale(1)}38%{opacity:.9}58%{opacity:0;transform:scale(1.9)}100%{opacity:0}}
@keyframes spin{to{transform:rotate(360deg)}}
@media (prefers-reduced-motion:reduce){.p,.ring{display:none}.core,.lit{animation:none}}
</style>"""

HEX = "476.0,230.0 453.0,269.8 407.0,269.8 384.0,230.0 407.0,190.2 453.0,190.2"
CORE = (
    '<g class="core" opacity=".9">'
    '<rect x="432.0" y="234.9" width="22" height="5.2" rx="2.6" style="fill:var(--b)" transform="rotate(90 443.0 237.5)"/>'
    '<rect x="419.0" y="242.4" width="22" height="5.2" rx="2.6" style="fill:var(--a)" transform="rotate(150 430.0 245.0)"/>'
    '<rect x="406.0" y="234.9" width="22" height="5.2" rx="2.6" style="fill:var(--b)" transform="rotate(210 417.0 237.5)"/>'
    '<rect x="406.0" y="219.9" width="22" height="5.2" rx="2.6" style="fill:var(--a)" transform="rotate(270 417.0 222.5)"/>'
    '<rect x="419.0" y="212.4" width="22" height="5.2" rx="2.6" style="fill:var(--b)" transform="rotate(330 430.0 215.0)"/>'
    '<rect x="432.0" y="219.9" width="22" height="5.2" rx="2.6" style="fill:var(--a)" transform="rotate(390 443.0 222.5)"/>'
    "</g>"
)


def wire(x0, y0, x1, y1):
    k = 0.55 * (x1 - x0)
    return f"M{x0:.1f} {y0:.1f}C{x0 + k:.1f} {y0:.1f} {x1 - k:.1f} {y1:.1f} {x1:.1f} {y1:.1f}"


def spread(i, n, lo, hi):
    return lo + (hi - lo) * i / (n - 1) if n > 1 else (lo + hi) / 2


def fan(i, n):
    return spread(i, n, 211, 249)


def render(data):
    names = data["inputs"]
    featured = data["featured"]
    missing = sorted(set(featured) - set(names))
    if missing:
        sys.exit(f"featured inputs not in flake: {', '.join(missing)}")
    labels = [(n, "") for n in featured]
    rest = len(names) - len(featured)
    if rest:
        labels.append((f"+{rest} more", ' class="m"'))

    rows, y = [], 64
    for header, items in (
        ("nixosConfigurations", data["nixos"]),
        ("homeConfigurations", data["home"]),
    ):
        rows.append(("h", header, y))
        for item in items:
            y += 24
            rows.append(("i", item, y))
        y += 38
    outs = [(label, row_y) for kind, label, row_y in rows if kind == "i"]
    height = max(440, outs[-1][1] + 26)

    ins = [
        (label, cls, spread(i, len(labels), 88, 416))
        for i, (label, cls) in enumerate(labels)
    ]
    in_paths = [wire(234, y, 388, fan(i, len(ins))) for i, (_, _, y) in enumerate(ins)]
    out_paths = [wire(472, fan(j, len(outs)), 650, y) for j, (_, y) in enumerate(outs)]

    desc = (
        f"{len(names)} flake inputs evaluate through flake.nix into "
        f"{len(data['nixos'])} NixOS hosts and {len(data['home'])} Home Manager profiles."
    )
    lines = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 920 {height}" width="920" height="{height}" role="img" aria-labelledby="t d">',
        '<title id="t">nix-config flake graph</title>',
        f'<desc id="d">{desc}</desc>',
        STYLE,
        f'<rect class="bg" width="920" height="{height}" rx="14"/>',
        '<text class="h" x="226" y="64" text-anchor="end">inputs</text>',
    ]
    lines += [f'<path class="w" d="{d}"/>' for d in in_paths + out_paths]
    lines += [
        f'<path class="p pi" pathLength="100" d="{d}" style="animation-delay:{0.11 * i:.2f}s"/>'
        for i, d in enumerate(in_paths)
    ]
    lines += [
        f'<path class="p po" pathLength="100" d="{d}" style="animation-delay:{0.09 * j:.2f}s"/>'
        for j, d in enumerate(out_paths)
    ]
    lines += [
        f'<polygon class="ring" points="{HEX}"/>',
        f'<polygon class="hex" points="{HEX}"/>',
        CORE,
        '<text class="fl" x="430" y="302" text-anchor="middle">flake.nix</text>',
    ]
    for label, cls, y in ins:
        lines.extend(
            [
                f'<text{cls} x="220" y="{y + 4.5:.1f}" text-anchor="end">{escape(label)}</text>',
                f'<circle class="dot" cx="230" cy="{y:.1f}" r="3.6"/>',
            ]
        )
    j = 0
    for kind, label, y in rows:
        if kind == "h":
            lines.append(f'<text class="h" x="664" y="{y}">{label}</text>')
            continue
        lines.extend(
            [
                f'<circle class="dot" cx="654" cy="{y}" r="3.6"/>',
                f'<circle class="lit" cx="654" cy="{y}" r="3.6" style="animation-delay:{0.09 * j:.2f}s"/>',
                f'<text x="664" y="{y + 4.5}">{escape(label)}</text>',
            ]
        )
        j += 1
    lines.append("</svg>")
    svg = "\n".join(lines) + "\n"
    ET.fromstring(svg)
    return svg


if __name__ == "__main__":
    sys.stdout.write(render(json.load(sys.stdin)))
