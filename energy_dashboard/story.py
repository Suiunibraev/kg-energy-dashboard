"""Scroll-driven opening scene for the Home page.

An illustrated Naryn valley that changes as the visitor scrolls: winter snow, spring melt filling the
reservoir, summer irrigation, and winter nights when the water turns turbines. It is built with CSS
scroll-driven animations only (no JavaScript), because Streamlit does not run scripts placed in markdown.
Browsers without support, and visitors who ask for reduced motion, get a still picture with the text below.

The picture is an illustration, not a chart: it carries no data. The only figures are in the last chapter
and are passed in from the same calculations the rest of the site uses.
"""

from __future__ import annotations

from dataclasses import dataclass
from html import escape


@dataclass(frozen=True)
class Chapter:
    kicker: str
    title: str
    body: str


def _chapter_keyframes(index: int, count: int) -> str:
    """Fade chapter `index` in and out across its slice of the scroll."""
    span = 100 / count
    start, end = index * span, (index + 1) * span
    fade = span * 0.18
    first = index == 0
    last = index == count - 1
    stops = []
    if first:
        stops.append("0% { opacity: 1; transform: none; }")
    else:
        stops.append(f"0%, {start:.1f}% {{ opacity: 0; transform: translateY(40px); }}")
        stops.append(f"{start + fade:.1f}% {{ opacity: 1; transform: none; }}")
    if last:
        stops.append("100% { opacity: 1; transform: none; }")
    else:
        stops.append(f"{end - fade:.1f}% {{ opacity: 1; transform: none; }}")
        stops.append(f"{end:.1f}%, 100% {{ opacity: 0; transform: translateY(-40px); }}")
    return f"@keyframes kg-ch-{index} {{ {' '.join(stops)} }}"


SCENE_CSS = """
.kg-scene { position: relative; margin: 0.4rem 0 1.4rem; }
.kg-stage { position: relative; }
.kg-frame {
    position: relative; height: 60vh; min-height: 360px; border-radius: 18px; overflow: hidden;
    background: #9fb6c8; box-shadow: 0 10px 30px rgba(20, 39, 61, 0.18);
}
.kg-sky { position: absolute; inset: 0; }
.kg-sky.winter { background: linear-gradient(180deg, #8ea7bd 0%, #c9d6e0 70%, #dfe6ea 100%); }
.kg-sky.spring { background: linear-gradient(180deg, #5f9bd0 0%, #a9cde6 65%, #e4eef2 100%); opacity: 0; }
.kg-sky.summer { background: linear-gradient(180deg, #e9a65a 0%, #f3cf8e 55%, #f8e6c2 100%); opacity: 0; }
.kg-sky.night { background: linear-gradient(180deg, #0b1626 0%, #172a44 60%, #24405f 100%); opacity: 0; }
.kg-art { position: absolute; inset: 0; width: 100%; height: 100%; }
.kg-art .snow { fill: #f7fafc; }
.kg-art .stars circle { fill: #ffffff; }
.kg-art .stars { opacity: 0; }
.kg-art .sun { fill: #ffe3a1; }
.kg-art .moon { fill: #f3f0e2; opacity: 0; }
.kg-art .lake { fill: #3d86b0; transform-box: fill-box; transform-origin: 50% 50%; transform: scale(0.72, 0.6); }
.kg-art .river { fill: none; stroke: #5aaed6; stroke-width: 7; stroke-linecap: round; stroke-dasharray: 1000; stroke-dashoffset: 1000; }
.kg-art .canal { fill: none; stroke: #5aaed6; stroke-width: 5; stroke-linecap: round; stroke-dasharray: 900; stroke-dashoffset: 900; }
.kg-art .field { fill: #b9a77a; }
.kg-art .field-green { fill: #6f9f4f; opacity: 0; }
.kg-art .lights rect { fill: #ffd27a; }
.kg-art .lights { opacity: 0; }
.kg-art .wire { fill: none; stroke: #ffd27a; stroke-width: 2.5; stroke-dasharray: 10 14; opacity: 0; }
.kg-art .dam-glow { fill: #ffd27a; opacity: 0; }

.kg-shade { position: absolute; inset: 0; background: linear-gradient(160deg, rgba(10,22,38,0.5) 0%, rgba(10,22,38,0.12) 45%, rgba(10,22,38,0) 65%); }
.kg-chapters { position: relative; }
.kg-ch { padding: 1.2rem 0 0.4rem; }
.kg-ch-kicker { font-size: 0.74rem; font-weight: 600; letter-spacing: 0.14em; text-transform: uppercase; color: #0e7c86; }
.kg-ch-title { font-family: "Source Serif", Georgia, serif; font-weight: 600; font-size: 1.6rem; line-height: 1.15; color: #1c2430; margin: 0.3rem 0 0.5rem; }
.kg-ch-0 .kg-ch-title { font-size: 2.4rem; }
.kg-ch-body { font-size: 1.02rem; line-height: 1.6; color: #3b4652; max-width: 34rem; }
.kg-ch-stats { display: flex; gap: 2.2rem; flex-wrap: wrap; margin-top: 0.9rem; }
.kg-ch-stat b { display: block; font-family: "Source Serif", Georgia, serif; font-size: 2.4rem; font-weight: 600; line-height: 1; }
.kg-ch-stat span { font-size: 0.85rem; opacity: 0.85; }
.kg-hint { display: none; }

@supports ((animation-timeline: view()) and (animation-range: 0% 100%)) {
@media (prefers-reduced-motion: no-preference) {
    .kg-scene { height: 520vh; view-timeline-name: --kg-scene; view-timeline-axis: block; margin-top: 0; }
    .kg-stage {
        position: sticky; top: 0.6rem; height: calc(100vh - 1.2rem); border-radius: 18px; overflow: hidden;
        box-shadow: 0 10px 30px rgba(20, 39, 61, 0.18);
    }
    .kg-frame { position: absolute; inset: 0; height: auto; min-height: 0; border-radius: 0; box-shadow: none; }
    .kg-chapters { position: absolute; inset: 0; pointer-events: none; }
    .kg-ch {
        position: absolute; left: clamp(1.2rem, 5vw, 3.6rem); top: clamp(1.4rem, 8vh, 5rem);
        max-width: min(36rem, 80%); padding: 0; opacity: 0;
    }
    .kg-ch-kicker { color: #9fe0e6; }
    .kg-scene .kg-ch-title { color: #ffffff !important; padding: 0 !important; font-size: clamp(1.8rem, 3.6vw, 3.1rem); text-shadow: 0 2px 18px rgba(0,0,0,0.25); }
    .kg-ch-body { color: #eef3f7; font-size: 1.08rem; text-shadow: 0 1px 10px rgba(0,0,0,0.3); }
    .kg-ch-stat b { color: #ffffff; }
    .kg-ch-stat span { color: #dfe8ef; }
    .kg-hint {
        display: block; position: absolute; right: 1.4rem; bottom: 1.2rem; color: #ffffff; opacity: 0.8;
        font-size: 0.8rem; letter-spacing: 0.12em; text-transform: uppercase;
    }
    .kg-scene .kg-anim { animation-timeline: --kg-scene; animation-range: contain 0% contain 100%; animation-fill-mode: both; animation-timing-function: linear; }

    @keyframes kg-spring { 0%, 18% { opacity: 0; } 26%, 40% { opacity: 1; } 48%, 100% { opacity: 0; } }
    @keyframes kg-summer { 0%, 40% { opacity: 0; } 48%, 58% { opacity: 1; } 66%, 100% { opacity: 0; } }
    @keyframes kg-night { 0%, 58% { opacity: 0; } 68%, 100% { opacity: 1; } }
    @keyframes kg-snow { 0%, 16% { opacity: 1; } 34%, 60% { opacity: 0.08; } 70%, 100% { opacity: 1; } }
    @keyframes kg-sun { 0% { transform: translate(0, 120px); } 50% { transform: translate(-260px, -40px); } 64%, 100% { transform: translate(-560px, 420px); } }
    @keyframes kg-moon { 0%, 60% { opacity: 0; transform: translateY(80px); } 72%, 100% { opacity: 1; transform: none; } }
    @keyframes kg-river { 0%, 18% { stroke-dashoffset: 1000; } 36%, 100% { stroke-dashoffset: 0; } }
    @keyframes kg-lake {
        0%, 20% { transform: scale(0.72, 0.6); } 40% { transform: scale(1.08, 1.12); }
        58% { transform: scale(0.94, 0.9); } 82%, 100% { transform: scale(0.78, 0.68); }
    }
    @keyframes kg-canal { 0%, 40% { stroke-dashoffset: 900; } 52%, 100% { stroke-dashoffset: 0; } }
    @keyframes kg-green { 0%, 42% { opacity: 0; } 54%, 60% { opacity: 1; } 70%, 100% { opacity: 0.25; } }
    @keyframes kg-lights { 0%, 62% { opacity: 0; } 72%, 100% { opacity: 1; } }
    @keyframes kg-wire { 0%, 62% { opacity: 0; stroke-dashoffset: 0; } 72% { opacity: 0.9; } 100% { opacity: 0.9; stroke-dashoffset: -240; } }
    @keyframes kg-shade-end { 0%, 80% { background-color: rgba(10,22,38,0); } 90%, 100% { background-color: rgba(10,22,38,0.45); } }
    @keyframes kg-hint { 0%, 6% { opacity: 0.8; } 12%, 100% { opacity: 0; } }

    .kg-sky.spring { animation-name: kg-spring; }
    .kg-sky.summer { animation-name: kg-summer; }
    .kg-sky.night { animation-name: kg-night; }
    .kg-art .snow { animation-name: kg-snow; }
    .kg-art .sun { animation-name: kg-sun; }
    .kg-art .moon { animation-name: kg-moon; }
    .kg-art .stars { animation-name: kg-lights; }
    .kg-art .river { animation-name: kg-river; }
    .kg-art .lake { animation-name: kg-lake; }
    .kg-art .canal { animation-name: kg-canal; }
    .kg-art .field-green { animation-name: kg-green; }
    .kg-art .lights { animation-name: kg-lights; }
    .kg-art .dam-glow { animation-name: kg-lights; }
    .kg-art .wire { animation-name: kg-wire; }
    .kg-shade { animation-name: kg-shade-end; }
    .kg-hint { animation-name: kg-hint; }
%CHAPTER_RULES%
}
}
"""

# Illustration only: mountains, the Naryn running into a reservoir, a dam, fields and a town.
SCENE_SVG = """
<svg class="kg-art" viewBox="0 0 1600 900" preserveAspectRatio="xMidYMid slice" aria-hidden="true">
  <g class="stars kg-anim">
    <circle cx="140" cy="90" r="2"/><circle cx="320" cy="60" r="1.5"/><circle cx="460" cy="130" r="2"/>
    <circle cx="610" cy="70" r="1.6"/><circle cx="780" cy="110" r="2.2"/><circle cx="930" cy="50" r="1.4"/>
    <circle cx="1080" cy="120" r="1.8"/><circle cx="1240" cy="70" r="2"/><circle cx="1400" cy="110" r="1.5"/>
    <circle cx="1530" cy="60" r="2"/><circle cx="700" cy="180" r="1.3"/><circle cx="1010" cy="190" r="1.5"/>
  </g>
  <circle class="sun kg-anim" cx="1180" cy="150" r="58"/>
  <circle class="moon kg-anim" cx="1320" cy="140" r="40"/>
  <polygon fill="#7c93a8" points="0,470 140,330 260,400 420,250 560,370 700,230 860,360 1000,250 1160,380 1300,240 1460,350 1600,290 1600,900 0,900"/>
  <g class="snow kg-anim">
    <polygon points="352,318 420,250 490,322 462,308 440,326 418,304 396,326 374,308"/>
    <polygon points="632,298 700,230 770,302 742,288 720,306 698,284 676,306 654,288"/>
    <polygon points="934,316 1000,250 1068,320 1040,306 1020,324 998,302 976,324 956,306"/>
    <polygon points="1232,308 1300,240 1370,312 1342,298 1320,316 1298,294 1276,316 1254,298"/>
    <polygon points="84,386 140,330 198,390 174,378 156,394 138,374 120,394 102,378"/>
  </g>
  <polygon fill="#566f84" points="0,560 200,430 360,520 540,400 720,520 900,420 1080,540 1260,430 1440,520 1600,460 1600,900 0,900"/>
  <path class="river kg-anim" d="M1300 250 C 1270 340, 1180 420, 1120 500 S 1000 600, 930 640"/>
  <path fill="#3f5b48" d="M0 640 C 260 590, 460 660, 760 630 S 1280 590, 1600 640 V900 H0Z"/>
  <path class="lake kg-anim" d="M560 668 C 640 626, 860 624, 950 664 C 890 704, 640 708, 560 668Z"/>
  <rect x="948" y="636" width="22" height="58" rx="3" fill="#d8d2c5"/>
  <circle class="dam-glow kg-anim" cx="959" cy="700" r="9"/>
  <path fill="#33503f" d="M0 730 C 300 700, 600 760, 900 735 S 1350 700, 1600 740 V900 H0Z"/>
  <path class="canal kg-anim" d="M972 690 C 1060 720, 1160 740, 1260 760 S 1450 800, 1600 820"/>
  <g transform="translate(-180 -10)">
    <polygon class="field" points="1120,790 1250,770 1290,815 1150,838"/>
    <polygon class="field" points="1300,800 1430,782 1470,830 1330,850"/>
    <polygon class="field" points="1180,850 1320,830 1360,880 1210,898"/>
    <polygon class="field" points="1380,860 1520,842 1560,890 1410,900"/>
  </g>
  <g transform="translate(-180 -10)"><g class="field-green kg-anim">
    <polygon points="1120,790 1250,770 1290,815 1150,838"/>
    <polygon points="1300,800 1430,782 1470,830 1330,850"/>
    <polygon points="1180,850 1320,830 1360,880 1210,898"/>
    <polygon points="1380,860 1520,842 1560,890 1410,900"/>
  </g></g>
  <path class="wire kg-anim" d="M960 650 L 800 700 L 660 750 L 560 790"/>
  <g transform="translate(220 0)"><g fill="#22303d">
    <rect x="180" y="780" width="46" height="70"/><rect x="232" y="760" width="38" height="90"/>
    <rect x="276" y="790" width="54" height="60"/><rect x="336" y="770" width="30" height="80"/>
    <rect x="372" y="800" width="48" height="50"/><rect x="120" y="805" width="52" height="45"/>
  </g>
  <g class="lights kg-anim">
    <rect x="190" y="792" width="7" height="7"/><rect x="208" y="810" width="7" height="7"/>
    <rect x="242" y="772" width="6" height="6"/><rect x="254" y="800" width="6" height="6"/>
    <rect x="288" y="802" width="7" height="7"/><rect x="308" y="818" width="7" height="7"/>
    <rect x="344" y="784" width="6" height="6"/><rect x="384" y="812" width="7" height="7"/>
    <rect x="132" y="816" width="7" height="7"/><rect x="152" y="828" width="7" height="7"/>
  </g></g>
  <rect x="0" y="848" width="1600" height="52" fill="#2a4234"/>
</svg>
"""


def scene_html(chapters: list[Chapter], stats: list[tuple[str, str]]) -> str:
    """Return the HTML (with its own <style>) for the scroll scene.

    `stats` is shown in the last chapter as big figures: (value, label) pairs, already formatted.
    """
    count = len(chapters)
    rules = "\n".join(
        _chapter_keyframes(index, count)
        + f"\n    .kg-ch-{index} {{ animation-name: kg-ch-{index}; }}"
        for index in range(count)
    )
    css = SCENE_CSS.replace("%CHAPTER_RULES%", rules)

    blocks = []
    for index, chapter in enumerate(chapters):
        heading_tag = "h1" if index == 0 else "div"
        stat_html = ""
        if index == count - 1 and stats:
            stat_html = '<div class="kg-ch-stats">' + "".join(
                f'<div class="kg-ch-stat"><b>{escape(value)}</b><span>{escape(label)}</span></div>'
                for value, label in stats
            ) + "</div>"
        blocks.append(
            f'<div class="kg-ch kg-ch-{index} kg-anim">'
            f'<div class="kg-ch-kicker">{escape(chapter.kicker)}</div>'
            f'<{heading_tag} class="kg-ch-title">{escape(chapter.title)}</{heading_tag}>'
            f'<div class="kg-ch-body">{escape(chapter.body)}</div>{stat_html}</div>'
        )

    return (
        f"<style>{css}</style>"
        '<div class="kg-scene">'
        '<div class="kg-stage"><div class="kg-frame">'
        '<div class="kg-sky winter"></div><div class="kg-sky spring kg-anim"></div>'
        '<div class="kg-sky summer kg-anim"></div><div class="kg-sky night kg-anim"></div>'
        f"{SCENE_SVG}"
        '<div class="kg-shade kg-anim"></div></div>'
        '<div class="kg-chapters">' + "".join(blocks) + "</div>"
        '<div class="kg-hint kg-anim">Scroll ↓</div>'
        "</div></div>"
    )
