"""Chinese pages: /zh-hans/ (Simplified) and /zh-hant/ (Traditional, Hong Kong usage).

Written once in Simplified Chinese. The Traditional pages are the same pages run through
OpenCC (s2t) and then HANT_WORDS, the Hong Kong word choices s2t does not make.
Called from tools/build_site.py, which passes itself in as B.
"""
import html

from opencc import OpenCC

_S2T = OpenCC("s2t")
HANT_WORDS = [("賬戶", "帳戶"), ("默認", "預設"), ("鏈接", "連結"), ("信息", "資訊"), ("打分", "評分"), ("周", "週"),
              ("纔", "才"), ("覈", "核"), ("爲", "為"), ("喫", "吃"), ("着", "著")]  # s2t emits the older forms
# Language-switch labels are fixed per language, so they must not go through s2t.
LABELS = {"⟦JIAN⟧": "简体", "⟦FAN⟧": "繁體"}
LANGS = {"zh-Hans": "/zh-hans/", "zh-Hant": "/zh-hant/"}
HTML_LANG = {"zh-Hans": "zh-Hans", "zh-Hant": "zh-Hant-HK"}
FONTS = {  # Latin in the site's faces, Chinese body in a system sans of the right script
    "zh-Hans": "'PingFang SC','Microsoft YaHei','Noto Sans SC'",
    "zh-Hant": "'PingFang HK','Microsoft JhengHei','Noto Sans TC'",
}
# Chinese headings in Source Han Serif (Noto Serif SC/TC), the CJK sibling of the site's
# Source Serif; Google Fonts serves it in slices, so a page loads only the glyphs it uses.
SERIF = {"zh-Hans": "Noto Serif SC", "zh-Hant": "Noto Serif TC"}
Q = [
    ("hyperliquid-trader-skill-or-luck", "这个 Hyperliquid 交易员是实力还是运气？", "实力还是运气？"),
    ("how-many-months-of-backtest", "回测或实盘记录要多少个月才够？", "要几个月？"),
    ("why-leaderboard-winner-is-not-evidence", "为什么排行榜第一名不算实力的证据？", "榜首不算证据"),
]
PRIVACY = "地址不会发送给我们。我们用 Cloudflare Web Analytics 统计页面访问，不使用 cookie；每完成一次检验，页面会向我们的接口记一次数，只带页面语言，不带别的。"


def hant(text):
    out = _S2T.convert(text)
    for a, b in HANT_WORDS:
        out = out.replace(a, b)
    return out


def finish(text, lang):
    if lang == "zh-Hant":
        text = hant(text)
    for k, v in LABELS.items():
        text = text.replace(k, v)
    return text


def months(t, sharpe):
    m = (t / sharpe) ** 2 * 12
    return f"{m:.0f} 个月" if m < 36 else f"{m / 12:.1f} 年"


def head(B, lang, title, desc, path, alt, extra=""):
    serif = SERIF[lang]
    style = (f'<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family={serif.replace(" ", "+")}:wght@500;600&display=swap">\n'
             f"<style>:root{{--serif:Newsreader,Georgia,'{serif}',{FONTS[lang]},serif;"
             f"--sans:Inter,{FONTS[lang]},system-ui,sans-serif}}"
             f":root[data-theme=dark]{{--serif:'IBM Plex Sans',{FONTS[lang]},system-ui,sans-serif;--sans:'IBM Plex Sans',{FONTS[lang]},system-ui,sans-serif}}"
             "h1,h2,h3{letter-spacing:0}h1{line-height:1.3}h2{line-height:1.35}</style>\n")
    return B.head(title, desc, path, extra=style + extra, lang=HTML_LANG[lang], alt=alt)


def header(B, P, lang, active, alt):
    cur = ' aria-current="page"'
    nav = [("wallet", "查钱包", P), ("ranking", "证据排名", f"{P}ranking/"), ("memo", "评估报告样例", f"{P}memo/sample/"), ("method", "方法", f"{P}method/"), ("agent", "AI agent", f"{P}agent/"), ("api", "API", f"{P}api/")]
    links = "".join(f'<a href="{u}"{cur if k == active else ""}>{t}</a>' for k, t, u in nav)
    switch = "".join(f'<a class="gh" href="{alt[k]}" hreflang="{k}" lang="{k}"{cur if k == lang else ""}>{t}</a>'
                     for k, t in (("zh-Hans", "⟦JIAN⟧"), ("zh-Hant", "⟦FAN⟧"), ("en", "EN")))
    return f"""<header class="site-header"><div class="container">
<a class="brand" href="{P}">{B.MARK}Evidence Deflator</a>
<nav class="nav" aria-label="主导航">{links}</nav>
<div class="header-cta">{B.THEME_TOGGLE}{switch}<a class="gh" href="{B.REPO}">{B.GH}<span>GitHub</span></a></div>
</div></header>
"""


def footer(B, P, scripts=""):
    qs = "".join(f'<li><a href="{P}q/{slug}/">{short}</a></li>' for slug, _, short in Q)
    return f"""<footer class="site-footer"><div class="container">
<div class="foot-grid">
 <div><a class="brand" href="{P}">{B.MARK}Evidence Deflator</a>
  <p style="margin-top:14px;max-width:340px">交易战绩是实力还是运气？开源的证据检验工具，看一份记录里有多少算数。</p></div>
 <div><h4>产品</h4><ul><li><a href="{P}">查 Hyperliquid 钱包</a></li><li><a href="/polymarket/">查 Polymarket 钱包（英文）</a></li><li><a href="{B.CHATGPT_URL}">ChatGPT 插件</a></li><li><a href="{B.TG_BOT}">Telegram 机器人</a></li><li><a href="{B.EXT_URL}">Chrome 插件</a></li><li><a href="/audits/">审计（英文）</a></li><li><a href="{P}api/">API 与 MCP</a></li><li><a href="{P}memo/sample/">评估报告样例</a></li><li><a href="{P}method/">方法</a></li><li><a href="/">英文版首页</a></li></ul></div>
 <div><h4>问题</h4><ul>{qs}</ul></div>
 <div><h4>项目</h4><ul><li><a href="{P}record/">我们的记分</a></li><li><a href="{B.REPO}">GitHub</a></li><li><a href="/privacy/">隐私（英文）</a></li><li><a href="/terms/">条款（英文）</a></li></ul></div>
</div>
<div class="foot-note"><span>开源 · MIT · v{B.VERSION}</span><span>统计估计，不构成投资建议。</span></div>
</div></footer>
<script src="/assets/site.js"></script>
{scripts}</body>
</html>
"""


WALLET_T = {
    "say": {
        "loses": ["在亏，而且不是运气差", "tag-red", "t 不高于 −2：在能测量的那些周里，这个钱包亏得太稳定，运气解释不了。"],
        "luck": ["像运气", "tag-red", "t 低于 2：这样的记录靠运气就经常出现，说明不了有没有实力。"],
        "clears_single": ["有希望，未证实", "tag-amber", "如果是随手挑中的钱包，这个强度够了：单靠运气，大约 44 次里才有 1 次能到这里。但对一个{FROM}找到的钱包，门槛是 t ≥ {BAR}，这份记录还没到。"],
        "clears_board": ["证据充分", "tag-green", "过了 t ≥ {BAR}，也就是{FROM}找到一个钱包时的门槛。假如这些人全都没有实力，单靠运气让任何一个人过这道线的概率只有约 2%。"],
        "too_short": ["还太早，看不出来", "tag-grey", "账户里至少有 $1,000 的历史不足 8 周。这不是对交易者的判决，只说明记录还不够长。"],
    },
    "tag": {"loses": "在亏", "luck": "像运气", "clears_single": "有希望", "clears_board": "证据充分", "too_short": "太早"},
    "found": {"q": "你是怎么找到这个钱包的？",
              "opts": [[1, "随手挑的，或别人推荐", "没看任何排名、随手"],
                       [10, "从 10 个左右的名单里挑", "从 10 个左右的名单里"],
                       [100, "从某个前 100 名里挑", "从某个榜单的前 100 名里"],
                       [0, "从 {N} 个{U}里挑", "从 {N} 个{U}里"]],
              "hint": "你从多大的范围里挑，决定了门槛有多高。如果是在排行榜上看到的，范围就是整个榜单。",
              "blindStrong": "过了 t ≥ 2.00，也就是随手挑中一个钱包时的门槛。没有实力的话，一份记录靠运气走到这里，大约 44 次里有 1 次。"},
    "luck": {"label": "对一个{FROM}找到的钱包，单靠运气走到这么强的概率", "most": "多半能", "certain": "几乎必然", "one": "{X} 次里 1 次", "units": [[1e12, " 万亿"], [1e8, " 亿"], [1e5, " 万", 1e4]]},
    "tLabel": "夏普 {S}",
    "recent": "近 30 天、约每天一个点：t = {T}（夏普 {S}），{N} 个区间。这是对近期记录更细的观察，不参与判决：只有周频序列覆盖全部历史，2026-12-09 的读数也事先写明用周频。",
    "btc": "扣掉 BTC 的涨跌之后：t = {T}（对 BTC 的 β 为 {B}，{N} 周）。上面的判决暂时仍按未扣的 t；正式切换会作为一次带日期的方法变更公布。",
    "meterAria": "t 与两个门槛", "meterT2": "t = 2 · 单次检验", "meterBest": "{N} 选 1 · {bar}",
    "notAddr": ["这不是 Hyperliquid 地址", "应为 0x 加 40 位十六进制字符。"],
    "reading": "正在读取公开记录…", "noReach": "连不上 Hyperliquid", "noHist": "这个地址没有历史记录",
    "months": {"noSharpe": "至少要有 8 周记录才能估计",
               "never": ["永远", "夏普为零或负数时，多长的记录都过不了门槛"],
               "done": "个月：记录已经过了门槛",
               "more": "如果夏普保持不变，过门槛还需要的记录",
               "unprovable": "如果夏普保持不变还需要的记录：超过 {H} 年，在任何现实的期限里都无法和运气区分", "yr": " 年", "mo": " 个月"},
    "notes": {"no_losing_week": "记录里没有一个亏损周。这和做市、吃资金费率或卖尾部风险的策略一致；t 衡量的是稳定性，不是一笔还没发生的亏损有多大。",
              "one_week_majority": "单独一周贡献了一半以上的收益，这份记录主要靠那一周撑着。",
              "pnl_outside_record": "全期盈亏的大部分记在账户不足 $1,000 的时段，无法换算成收益率。结论只覆盖能测量的那些周。",
              "short_vol_shape": "大多数周都在赚，但收益分布负偏：很多次小赚，少数几次大亏。这是卖波动率或亏损加仓（马丁格尔）的典型形态。t 奖励的是平稳的周，在那次大亏到来之前，可能把这样的记录判得很强；看判决前，先看下面的最深回撤。"},
    "wnote": "历史起于 {start}。{now} UTC 读取自 api.hyperliquid.xyz。",
    "dd": {"shape": "盈利周占比：{up}%。周收益偏度：{sk}（低于 −1 且大多数周在赚，意味着少数几次大亏）。",
           "peak": "现在处在峰值。历史最深回撤：周收益率累计 −{deep}%。",
           "below": "低于峰值：峰值以来的周收益率加起来是 −{now}%，已持续 {wk} 周。按同样方法量，历史最深回撤：−{deep}%。",
           "share": "如果优势就是记录显示的这么大，这样的记录有 {share}% 的时间至少处在这么深的回撤里：{read}",
           "ordinary": "对它来说是正常回撤。",
           "unusual": "少见，但不算离谱。",
           "rare": "很少见。要么是运气差，要么优势比记录显示的小。",
           "noEdge": "记录没有显示正的优势，所以对它来说没有哪种回撤算正常。"},
    "charts": {"curveCap": "记录本身：从起点开始把周收益率相加。阴影是从峰值回落的当前回撤。",
               "curveAria": "记录的累计周收益率", "frozen": "冻结",
               "projCap": "假如夏普保持 {S}：记录越长 t 怎么增长，以及什么时候能到各道门槛。",
               "projNone": "没有测到正的优势，同样的记录再长也不会让 t 变大。",
               "projAria": "t 随记录长度的预测", "now": "现在", "over30": "30 年以上",
               "nextMore": "更长的记录：夏普保持 {S} 的话，大约再要 {m} 才能到 {BAR} 的门槛。",
               "nextUnprovable": "无法证明：夏普保持 {S} 的话，到 {BAR} 的门槛大约还要 {m}，超过了我们视为现实的 {H} 年（一个平台、一种策略能持续的时间）。同样的记录再长也定不了；只有更稳的优势，或者从更小的范围里挑出来，才可能。",
               "nextNoEdge": "出现正的优势：夏普为零或负数时，多长的记录都过不了任何门槛。",
               "nextCohort": "前向记录：这个钱包是 2026-10-14 冻结的 200 个之一，冻结之后的记录单独计分，2026-12-09 首读。",
               "nextNotCohort": "前向记录：只有你选中它之后的结果才能检验这次选择。记下今天的日期，过一段时间再查。",
               "nextDd": "一次比上面那些深得多的回撤：那意味着优势比记录显示的小。"},
    "unitAcct": "账户", "unitVault": "金库（vault）",
    "vault": "这是一个金库（vault）：{name}。管理人自己持有 {lf}%，从存款人的盈利里抽 {c}%；分数按金库抽成前的盈亏计算。",
    "vaultBar": "门槛按「从 Hyperliquid 列出的 {NV} 个金库里挑出」计算，包括已关闭的。",
}


def money(x):
    x = float(x)
    return f"${x/1e6:,.1f}M" if abs(x) >= 1e6 else f"${x/1e3:,.0f}k"


def wallet_page(B, hl, lang):
    P = LANGS[lang]
    pnl, roi, c = hl["boards"]["pnl"], hl["boards"]["roi30"], hl.get("cohort")
    N, bar, day = pnl["ranked_from"], pnl["t_bar_best_of_n"], hl["fetched"][:10]
    scored = sorted((r for r in pnl["rows"] if r["t"] is not None), key=lambda r: -r["t"])
    examples = [("PnL 榜前 100 里 t 最高的", scored[0]["address"]),
                ("PnL 榜前 100 的中位数", scored[len(scored) // 2]["address"]),
                ("30 日 ROI 榜第 1", roi["rows"][0]["address"])]
    ex = "".join(f'<button class="linkbtn" data-ex="{a}">{t}</button>' for t, a in examples)

    rows = ""
    for r in pnl["rows"][:15]:
        t = "—" if r["t"] is None else f"{r['t']:.2f}"
        w = 0 if r["t"] is None else min(abs(r["t"]) / bar, 1) * 100
        neg = " neg" if (r["t"] or 0) < 0 else ""
        dag = "<sup>†</sup>" if "pnl_outside_record" in r["flags"] else ""
        a = r["address"]
        vtag = f' <span class="tag tag-grey">金库 · {html.escape(r["vault"])}</span>' if r.get("vault") else ""
        rows += (f'<tr><td class="r">{r["rank"]}</td><td><a class="mono" href="{P}?a={a}">{a[:6]}…{a[-4:]}</a>'
                 f'{" · " + html.escape(r["display"]) if r.get("display") else ""}{vtag}</td><td class="r">{money(r["pnl_all_time"])}</td>'
                 f'<td class="r">{r["weeks"] if r["weeks"] else "—"}</td><td class="r">{t}{dag}</td>'
                 f'<td><span class="mbar"><span class="track"><span class="fill{neg}" style="width:{w:.1f}%"></span>'
                 f'<span class="t2" style="left:{2 / bar * 100:.1f}%"></span></span></span></td></tr>')

    k = pnl["n_t_ge_bar"]
    g, pw = B.grades(pnl["rows"], bar), B.power(bar, pnl["rows"])
    verdict_h2 = (f"榜单按利润排名。前 100 名里，还没有一个证据充分；{g['promising']} 个有希望，未证实。" if k == 0 else
                  f"榜单按利润排名。前 100 名里，{k} 个证据充分，{g['promising']} 个有希望，未证实。")
    n_corr = sum(r["t"] >= 2.6 for r in pnl["rows"] if r["t"] is not None)
    why = f"""
 <details class="why"><summary>为什么没有人过线？这把尺子会说「过」吗？</summary>
  <p><b>一个没有被证实的实力的榜单，看起来就是 0。</b>假如这 {N:,} 个账户全都没有实力，单靠运气让任何一个人过 {bar:.2f} 的概率只有约 2%：门槛就是这样定的。</p>
  <p><b>它会说「过」，只是记录还太短。</b>真实夏普为 S 的交易者，记录达到不同长度时过 {bar:.2f} 的概率：</p>
  {B.power_table_html(pw, bar, "zh")}
  <p>这前 100 名的记录长度中位数是 {pw['median_years']:.1f} 年。假如这 {g['scored']} 个人每一个的真实夏普都是 3，按他们各自的记录长度，到现在应该约有 {pw['expect_s3']:.0f} 个过线。实际是 {g['strong']} 个。</p>
  <p>门槛有多高，还取决于账户之间有多独立：每个账户都算独立下注时是 {bar:.2f}；考虑到很多账户做法相近，按我们的粗估约 2.6（有 {n_corr} 个过）。<a href="{P}method/#yes">这把尺子会说「过」吗</a>。</p>
 </details>"""

    cohort_html = ""
    if c:
        frozen = c["frozen_at"][:10]
        reading = (f'<div><b class="c-accent">{c["n_t_ge_2"]} / {c["scored"]}</b><span>冻结以来的记录达到 t = 2</span></div>' if c["scored"] else
                   f'<div><b>{c["first_readings"]}</b><span>首次读数：钱包要在冻结后累积 8 周记录才有 t 值</span></div>')
        cohort_html = f"""
<section><div class="container">
 <div class="sec-head"><div><div class="eyebrow">前向记录 · {frozen} 冻结</div><h2 style="margin-top:12px">同样这 {c['members']} 个钱包，只按从冻结那一刻起的表现打分。</h2>
 <p>回头翻出来的战绩，都是事后挑过的。所以我们在 {frozen} 把当天两个前 100 名单冻结下来，每天公开每个钱包在那一刻之后的表现。冻结之前的一概不算，名单也改不了：它的哈希值在下面，修改历史在 git 里。</p></div></div>
 <div class="stats" style="margin:8px 0 18px">
  <div><b>{c['members']}</b><span>个钱包，冻结于 {c['frozen_at'].replace('T', ' ').replace('Z', ' UTC')}</span></div>
  {reading}
  <div><b>每天</b><span>由仓库里的定时任务从公开 API 刷新</span></div>
 </div>
 <p class="muted small mono" style="overflow-wrap:anywhere">{html.escape(c['file'])} · sha256 {c['sha256']}</p>
 <div class="btns" style="margin-top:12px"><a class="btn btn-secondary" href="/data/hl/{html.escape(c['file'])}">冻结名单</a><a class="btn btn-secondary" href="/data/hl/latest.json">每日分数（JSON）</a><a class="btn btn-secondary" href="{P}record/">什么结果算我们错</a></div>
</div></section>
"""

    alt = {"en": "/wallet/", **LANGS}
    T = dict(WALLET_T, selfPath=P, countUrl=f"https://api.evidencedeflator.com/api/count?k=web&l={lang.lower()}")
    page = head(B, lang, "查 Hyperliquid 钱包：实力还是运气 · Evidence Deflator",
                "贴入任意 Hyperliquid 地址，看它的战绩能不能和运气分开，还差几个月才够。", P, alt,
                extra=B.ld({**B.APP_LD, "@type": "WebApplication", "name": "Evidence Deflator · 查 Hyperliquid 钱包",
                            "url": B.SITE + P, "operatingSystem": "Web", "inLanguage": HTML_LANG[lang]})) + header(B, P, lang, "wallet", alt) + f"""
<main>
<div class="container page-head">
 <div class="eyebrow"><span class="dot"></span>Hyperliquid · 钱包检验 · 公开数据，在你的浏览器里计算</div>
 <h1>贴一个 Hyperliquid 地址，看它的战绩有多少算数。</h1>
 <p class="lede">{B.coin_line(N, "zh")}排行榜按利润排名，我们按「这份记录有多难用运气解释」排名。这个页面读取钱包公开的盈亏历史，只回答一个问题：证据有多强，还要多久才可能够强？</p>
 <form class="wcheck" id="wform" autocomplete="off">
  <input id="waddr" name="a" placeholder="0x… Hyperliquid 地址" spellcheck="false" aria-label="Hyperliquid 地址">
  <button class="btn btn-primary" type="submit">检验 <span class="arr">→</span></button>
 </form>
 <div class="wex muted small">试试：{ex}</div>
 <p class="muted small elsewhere">也可以在 <a href="{B.CHATGPT_URL}" rel="noopener">ChatGPT 里装插件</a>（在对话里问钱包），在 <a href="{B.TG_BOT}" rel="noopener">Telegram 上用 @SkillOrLuckBot</a>（发地址，回结论），或装 <a href="{B.EXT_URL}" rel="noopener">Chrome 插件</a>，在 Hyperliquid、Binance 和 OKX 跟单页面上直接显示结论。</p>
 <p class="small" style="margin-top:6px">手上是一段业绩宣称，不是地址？<a href="{P}claim/">贴宣称原文 →</a></p>
 <p class="small" style="margin-top:6px">在做或在评估 AI 交易 agent？它跑了 N 次回测，<a href="{P}agent/">最好的那个还值多少 →</a></p>
 <p class="muted small" style="margin-top:6px">准备把钱交给某个交易员或金库？看看<a href="{P}memo/sample/">一页评估报告样例</a>（以 HLP 金库为例）。</p>
</div>

<div class="container" id="wout" hidden>
 <div class="instrument wres">
  <div class="instrument-head"><span class="t mono" id="wid"></span><span id="wtag"></span></div>
  <div class="instrument-body"><h2 id="whead" style="margin:18px 4px 6px"></h2><p id="wsub" class="muted" style="margin:0 4px 10px"></p>
   <p id="wvault" class="muted small" style="margin:0 4px 10px" hidden></p>
   <div class="wfound" id="wfound" role="group" hidden></div>
   <div class="chart" id="wmeter"></div></div>
  <div class="instrument-foot">
   <div><b id="wl">—</b><span><b class="mono" id="wlp" style="display:inline;font-size:inherit"></b> · <span id="wll">单靠运气走到这么强的概率</span></span></div>
   <div><b id="ww">—</b><span>账户高于 $1k 的周数</span></div>
   <div><b id="wm">—</b><span id="wml">按当前夏普，过门槛需要的记录月数</span></div>
   <div><b id="wt">—</b><span>t 值，已按记录长度校正（≈ 夏普 × √年数）· <span id="ws">年化夏普比率（按周）</span></span></div>
  </div>
 </div>
 <p class="muted small" id="wrecent" style="margin:10px 4px 0" hidden></p>
 <p class="muted small" id="wbtc" style="margin:10px 4px 0" hidden></p>
 <div class="wcharts" id="wcharts" hidden>
  <figure class="wfig"><figcaption id="wcurvecap"></figcaption><div class="chart" id="wcurve"></div></figure>
  <figure class="wfig"><figcaption id="wprojcap"></figcaption><div class="chart" id="wproj"></div></figure>
 </div>
 <ul class="wflags" id="wflags"></ul>
 <div class="wdd" id="wdd" hidden><p id="wddt"></p></div>
 <div class="wnext" id="wnextbox" hidden><h3>什么会改变这个结论</h3><ul id="wnext"></ul></div>
 <p class="wcta">正在决定要不要把钱交给这份记录？<a href="{P}memo/sample/">看看一页评估报告包括什么</a> · <a href="{B.ISSUE_AUDIT}">申请一份</a>。</p>
 <details class="wfine"><summary>据此行动之前请读</summary>
  <p>t 说的是这份记录本身，不是跟单能赚多少。跟单者总在交易者之后下单，规模也不同；持仓越短，这段延迟吃掉的优势越多。</p>
  <p>回撤读数用的优势是在同一份记录上量出来的，而这份记录通常是因为表现好才被找到的，所以优势更可能偏高；真实优势更小的话，回撤会比这里说的更常见。这是一个读数，不是持有或卖出的信号。</p>
 </details>
 <div class="btns" style="margin:18px 0 8px"><button class="btn btn-secondary copy" id="wcopy" data-copy=""><span class="cp">复制这个结果的链接</span><span class="ok">已复制</span></button>
  <a class="btn btn-secondary" id="whl" href="#" rel="noopener">在 Hyperliquid 上查看</a></div>
 <p class="muted small" id="wnote"></p>
</div>

<section><div class="container">
 <div class="sec-head"><div><div class="eyebrow">Hyperliquid，按证据排名，不按利润 · {day}</div><h2 style="margin-top:12px">{N:,} 个账户里，最难用运气解释的几份记录</h2>
 <p>「随手挑中，单靠运气」指的是：如果你没看任何排名、随手挑中这份记录，没有实力也能做到这么强的概率。从 {N:,} 个账户里挑第一，这种强度靠运气本来就会出现，所以还没有一个过 {bar:.2f}。</p></div><a class="more" href="{P}ranking/">名人战绩，同一把尺子 →</a></div>
 {B.evidence_rank_html(hl, lang, P)}
 <p class="muted small" style="margin-top:8px">取自全期 PnL 和 30 日 ROI 两个前 100 名。判决按 t；扣掉 BTC 后的 t 并列显示，正式切换会作为一次带日期的方法变更公布。</p>
</div></section>

<section><div class="container">
 <div class="sec-head"><div><div class="eyebrow">Hyperliquid 官方排行榜，重新打分 · {day}</div><h2 style="margin-top:12px">{verdict_h2}</h2></div></div>
 <div class="stats" style="margin:8px 0 26px">
  <div><b class="c-accent">{k} / {pnl['scored']}</b><span>全期 PnL 前 100 中证据充分的：过「{N:,} 选 1」门槛（t ≥ {bar:.2f}）</span></div>
  <div><b>{g['promising']} / {pnl['scored']}</b><span>有希望，未证实：t ≥ 2，随手挑中的钱包到这里就够了</span></div>
  <div><b>{pw['median_years']:.1f} 年</b><span>这里的记录长度中位数；真实夏普为 3 的人要 {pw['even_odds'][3]:.1f} 年才有一半把握过线</span></div>
  <div><b class="c-accent">{roi['n_t_ge_bar']} / {roi['scored']}</b><span>30 日 ROI 前 100（账户 ≥ $10k）中证据充分的；{roi['n_t_ge_2'] - roi['n_t_ge_bar']} 个有希望。</span></div>
 </div>
 {why}
 <div class="table-wrap"><table class="data"><thead><tr><th class="r">PnL 排名</th><th>钱包</th><th class="r">全期 PnL</th><th class="r">周数</th><th class="r">t</th><th>占门槛的比例</th></tr></thead><tbody>{rows}</tbody></table></div>
 <p class="muted small" style="margin-top:10px">门槛：单个结果需要 t ≥ 2；从 N 个账户的榜单里扫出来的钱包，要过「N 选 1」的门槛，这里是 {bar:.2f}。† 这个钱包的大部分盈亏是在账户不足 $1,000 时记下的，无法换算成收益率；t 只覆盖能测量的那些周。全部 {pnl['shown']} + {roi['shown']} 行见 <a href="/data/hl/latest.json">latest.json</a>（由 <a href="{B.REPO}/blob/main/tools/build_hl_board.py"><code>tools/build_hl_board.py</code></a> 生成）。</p>
</div></section>
{cohort_html}
<section><div class="container narrow prose">
 <h2>怎么读一个钱包</h2>
 <p><strong>收益率来自盈亏，不来自账户余额。</strong>账户余额会随充值和提现变化，盈亏不会。每周收益率 = 累计盈亏在这一周的变化 ÷ 周初的账户价值。周初账户低于 $1,000 的周跳过。</p>
 <p><strong>按周算，因为历史数据就是这样存的。</strong>Hyperliquid 较早的历史大约一周一个点，最近的几分钟一个点。所有数据放到同一个周网格上；没有新数据点的周并入下一周，不记为零。</p>
 <p><strong>短记录不会被高估。</strong>只有几周数据算出来的 t 尾部很厚：8 周记录、完全没有实力，t ≥ 2 出现的频率大约是门槛假设的两倍。所以 t 取自按记录有效自由度计算的 Student t 分布（靠少数几段长间隔撑起来的记录，自由度更低），再换回常用的尺度。记录长时，它接近 夏普 × √年数；记录短时会更低。已检验：没有实力时，无论历史采样多稀疏，达到 2 的比例都保持在名义上的 2.3%。</p>
 <p><strong>两个门槛。</strong>如果你没有经过任何筛选就来看这个钱包，t ≥ 2 是常用门槛。如果你是在排行榜上排序找到它的，你就是从很多个里挑了最好的那个，门槛会随候选数量上升（对 {N:,} 个账户做 Bonferroni 校正：{bar:.2f}）。大多数人都是在排行榜上找到钱包的。这个门槛把每个账户都当作独立的；做法相近的账户其实算不上那么多次独立下注，考虑这一点门槛会降到约 2.6，但这只是<a href="https://github.com/Beltran12138/evidence-deflator#a-track-record-with-no-model-behind-it">粗估</a>（数量级，不是测量值）。</p>
 <p><strong>t 看不到什么。</strong>还没发生的尾部风险。卖保险式的策略可以很长时间没有一个亏损周。记录里没有亏损周、或者某一周贡献了大部分收益时，页面会标出来。按近期波动率调整仓位的卖方，在大亏之前、以及缩小仓位后的大亏前后，每周看起来都可能很正常，这些提示可能抓不到它。</p>
 <p><strong>别的钱包。</strong>这里只评你贴进来的这一个地址。它的主人在别的钱包里赚多少，跟这个钱包的人拿不到。反过来，一个人开十个钱包、只晒最好的那个，等于从十份记录里挑了最好的一份，门槛应该更高；他有几个钱包，我们看不到。</p>
 <p><strong>回撤读数。</strong>大多数钱是在一段好表现之后进来的，又在随后的回撤里离开，而那次回撤往往很正常。一位基金经理说，策略收益和投资者实际收益之间的差距「通常是最大的成本」（<a href="https://www.toptradersunplugged.com/podcast/why-investors-keep-getting-trend-following-wrong-ft-patrick-welton/" rel="noopener">Patrick Welton，Top Traders Unplugged</a>）。所以页面会显示记录现在比自己的峰值低多少（把峰值以来的周收益率直接相加，和 t 用的是同一组收益率；账户会充值和提现，复利算出来的是一个没人真正持有过的组合），以及优势和波动都与它相同的记录，有多少比例的时间至少处在这么深的回撤里。低于 2% 少见到足以怀疑优势；10% 以上算正常。这个比例来自带漂移随机游走的回撤分布，针对按周采样做了修正，并用模拟核对过。</p>
 <p><strong>证据不等于跟单能拿到的结果。</strong>t 衡量的是交易者自己做出的记录。跟单者在交易者之后入场，规模和费用都不同；持仓越短，延迟吃掉的优势越多，$5 万能做的规模放到 $500 万可能会推动价格。过了门槛的记录是关于这个交易者的证据，不是对你收益的预测。</p>
 <p><strong>算进了什么。</strong>Hyperliquid 为这个账户记录的盈亏：永续，以及现货账户（HIP-4 结果合约也记在这里）。HyperEVM 上的交易不在其中，比如 Papertrade 或 HyperEVM 上的期权协议。在 HyperEVM 上卖期权、用永续对冲的钱包，这里只看得到对冲那一侧。</p>
 <p class="muted small">不构成投资建议。公开数据来自 <code>api.hyperliquid.xyz</code>，由你的浏览器直接读取。{PRIVACY} 方法：<a href="{P}method/">方法</a>、Lo (2002)、Bailey &amp; López de Prado (2014)。</p>
</div></section>
</main>
""" + footer(B, P, B.wallet_scripts(N, T, (hl.get("vaults") or {}).get("listed")))
    return finish(page, lang)


def question_pages(B, hl, lang):
    P = LANGS[lang]
    pnl, roi = hl["boards"]["pnl"], hl["boards"]["roi30"]
    N, day = pnl["ranked_from"], hl["fetched"][:10]
    bn, b100 = B._bar(N), B._bar(100)
    top10 = pnl["rows"][:10]
    outside = sum("pnl_outside_record" in r["flags"] for r in top10)
    unscored10 = sum(r["t"] is None for r in top10)
    api = f"，或者 <code>GET {B.API_HOST}/api/wallet?a=0x…</code>" if B.API_HOST else ""
    form = (f'<form class="wcheck" action="{P}" method="get" autocomplete="off" style="margin:22px 0">'
            '<input name="a" placeholder="0x… Hyperliquid 地址" spellcheck="false" aria-label="Hyperliquid 地址">'
            '<button class="btn btn-primary" type="submit">检验 <span class="arr">→</span></button></form>')
    r_ = ' class="r"'
    th = lambda *cols: "".join(f'<th{r_ if i else ""}>{c}</th>' for i, c in enumerate(cols))

    bodies = {
        "hyperliquid-trader-skill-or-luck": (
            f"把地址贴到下面。{day}，Hyperliquid 全期 PnL 前 100 里有 {pnl['scored']} 个钱包历史够长、可以打分。假如你是随手挑中它们的，"
            f"其中 {pnl['n_t_ge_2']} 个能过常用检验（t ≥ 2）；如果你是从 {N:,} 个账户的榜单里排序找到的，门槛是 t ≥ {bn:.2f}，"
            f"过了的有 {pnl['n_t_ge_bar']} 个。30 日 ROI 前 100 可打分的 {roi['scored']} 个里，分别是 {roi['n_t_ge_2']} 个和 {roi['n_t_ge_bar']} 个。",
            f"""{form}
<h2>这个检验做什么</h2>
<p>它读取钱包在 Hyperliquid 上的公开历史，换算成周收益率（累计盈亏在这一周的变化 ÷ 周初账户价值，所以充值和提现不算收益），再问这份记录有多强：t = 年化夏普 × √年数，并针对短记录和不规则记录做了校正。</p>
<h2>该用哪个门槛</h2>
<p>如果有人只发给你这一个钱包、你没有别的候选，t ≥ 2 是常用门槛。如果你是在排行榜上找到它的，它就是 {N:,} 个里最好的那个，人这么多，总有人正好走运。{N:,} 选 1 的门槛是 t ≥ {bn:.2f}（Bonferroni 校正）。大多数人都是在排行榜上找到钱包的。这个门槛把每个账户都当作独立的；做法相近的账户其实算不上那么多次独立下注，考虑这一点门槛会降到约 2.6，但这只是<a href="https://github.com/Beltran12138/evidence-deflator#a-track-record-with-no-model-behind-it">粗估</a>（数量级，不是测量值）。</p>
<h2>结论看不到什么</h2>
<p>卖保险式的策略可以很长时间没有亏损周。页面会标出三种情况：没有亏损周；某一周贡献了大部分收益；大部分盈亏是在账户不足 $1,000 时记下的、无法换算成收益率。{day} 的 PnL 前 10 里，有 {outside} 个带最后这个标记，{unscored10} 个可测量的历史太短，根本打不了分。</p>
<p>在 AI 助手里用：MCP 工具 <code>hyperliquid_wallet</code>{api}，或者<a href="{B.REPO}">仓库</a>里的 skill。</p>"""),
        "how-many-months-of-backtest": (
            f"如果真实年化夏普是 1，单个结果要约 48 个月才能达到 t = 2；夏普 2 要 12 个月。如果这个结果是试了很多次里最好的那个，需要更久："
            f"100 选 1 要 t ≥ {b100:.2f}，夏普 1 时是 {months(b100, 1)}。",
            f"""<h2>公式</h2>
<div class="eq">t = 夏普 × √年数        所需月数 = (t / 夏普)² × 12</div>
<p>这是 Lo (2002) 在收益独立同分布假设下的结果，所以是下限：收益有自相关时需要更久。</p>
<h2>对照表</h2>
<div class="table-wrap"><table class="lb-table"><thead><tr>{th("真实夏普", "单个结果（t ≥ 2）", f"100 选 1（t ≥ {b100:.2f}）", f"{N:,} 选 1（t ≥ {bn:.2f}）")}</tr></thead><tbody>
{"".join(f'<tr><td>{sh}</td><td class="r">{months(2, sh)}</td><td class="r">{months(b100, sh)}</td><td class="r">{months(bn, sh)}</td></tr>' for sh in (0.5, 1, 2, 3))}
</tbody></table></div>
<h2>哪些月份算数</h2>
<p>只有没被拿来拟合的月份才算。用大语言模型跑的回测，模型训练截止日之前的月份无法排除被模型见过，只有截止日之后的月份是干净的。<a href="/check/">Check a backtest（英文）</a>会帮你切分时间窗。对于你准备跟单的交易员，只有你选中他之后的记录，才检验得了你这次选择。</p>
<p>每一个试过的变体都要算上，包括被丢掉的。AI agent 一分钟就能试五十个；<a href="{B.REPO}">仓库</a>里的插件会边跑边计数。</p>"""),
        "why-leaderboard-winner-is-not-evidence": (
            f"因为榜首是很多次抽签里的最大值。{N:,} 个账户里，光靠运气就总会有人走运；{N:,} 选 1 要过 t ≥ {bn:.2f}，而不是 2。"
            f"{day}，Hyperliquid 全期 PnL 前 100 里可打分的 {pnl['scored']} 个钱包中，过了的有 {pnl['n_t_ge_bar']} 个。",
            f"""<h2>门槛随候选数量上升</h2>
<div class="table-wrap"><table class="lb-table"><thead><tr>{th("候选数量", "需要的 t")}</tr></thead><tbody>
{"".join(f'<tr><td>{n:,}</td><td class="r">{B._bar(n):.2f}</td></tr>' for n in (1, 10, 100, 1000, N))}
</tbody></table></div>
<p>这个门槛保证：一个没有实力的账户在整个榜单任何位置过线的概率，仍然是单次检验允许的 2.3%（对 α = 1 − Φ(2) 做 Bonferroni 校正）。把每个账户都当成独立的，在账户互相跟单时会高估这个惩罚；真正独立的下注数量未知，所以这张表给的是门槛的上限，合理的范围在它下面。</p>
<h2>利润排名不是收益率排名</h2>
<p>PnL 榜按美元排。收益率普通的大账户，会排在收益率惊人的小账户前面；记在几乎空账户里的盈亏，根本换算不成收益率。{day} 的全期 PnL 前 10 里，有 {outside} 个钱包的大部分盈亏是在账户不足 $1,000 时记下的。</p>
<h2>什么才算数</h2>
<p>事后找出来的记录，本来就是因为看起来好才被挑中的。干净的检验是前向的：先冻结名单，再看。我们在 2026-10-14 冻结了榜单前列的 200 个钱包，在<a href="{P}">钱包页面</a>公开每个钱包此后的表现。</p>"""),
    }
    others = "".join(f'<li><a href="{P}q/{slug}/">{q}</a></li>' for slug, q, _ in Q)
    for slug, q, _ in Q:
        lead, rest = bodies[slug]
        alt = {"en": f"/q/{slug}/", **{k: f"{v}q/{slug}/" for k, v in LANGS.items()}}
        faq = B.ld({"@type": "FAQPage", "inLanguage": HTML_LANG[lang], "mainEntity": [{"@type": "Question", "name": q,
                    "acceptedAnswer": {"@type": "Answer", "text": lead}}]})
        page = head(B, lang, f"{q} · Evidence Deflator", lead[:160], f"{P}q/{slug}/", alt, extra=faq) + header(B, P, lang, slug, alt) + f"""
<main class="container article"><div class="split">
<article class="prose">
<div class="eyebrow"><span class="dot"></span>问题 · 数据截至 {day}</div>
<h1 style="margin-top:16px">{q}</h1>
<p class="lede" style="margin-top:14px">{lead}</p>
{rest}
<h2>相关问题</h2><ul>{others}</ul>
<p class="muted small">数字每天根据 <a href="/data/hl/latest.json">latest.json</a> 重建。方法：<a href="{P}method/">方法</a>。不构成投资建议。</p>
</article></div></main>
""" + footer(B, P)
        yield f"{P.strip('/')}/q/{slug}/index.html", finish(page, lang)


def method_page(B, lang):
    M = B.masters()
    P = LANGS[lang]
    m = B.method_numbers()
    alt = {"en": "/method/", **{k: f"{v}method/" for k, v in LANGS.items()}}
    page = head(B, lang, "方法 · Evidence Deflator", "Evidence Deflator 怎么算：开卷月数、需要多少干净月份、挑选之后的门槛，以及一个排行榜最早哪天能分出赢家。",
                f"{P}method/", alt) + header(B, P, lang, "method", alt) + f"""
<main class="container article"><div class="split">
<article class="prose">
<div class="eyebrow"><span class="dot"></span>方法</div>
<h1 style="margin-top:16px">用任何人都说得清的输入，做最朴素的算术</h1>
<p class="lede" style="margin-top:14px">本站每一个数字，都能用仓库里的脚本从公开数据重新算出来。不依赖我们自己的模型，也不需要策略的代码。</p>

<h2 id="wallet">0 · Hyperliquid 钱包</h2>
<p>钱包检验的算法写在<a href="{P}">钱包页面</a>底部「怎么读一个钱包」：周收益率来自盈亏（充值提现不算收益），t 按记录的有效自由度做小样本校正，门槛按挑选范围用下面第 3 节的 Bonferroni 公式抬高。</p>
<p><strong>出入金怎么处理。</strong>每周收益率 = 这一周 Hyperliquid 为账户记录的盈亏变化 ÷ 周初的账户价值。Hyperliquid 的盈亏记录不含充值和提现，所以资金进出只改变账户价值，永远不会被算成盈利或亏损；但它会改变之后几周的分母，收益率总是相对于当周开始时账户里的钱来算。周初账户不足 $1,000 的周不计入，因为本金太小，普通的金额波动会变成极端的收益率；大部分盈亏落在这些周里时，页面会标出来。</p>
<p><strong>门槛的两种算法。</strong>Bonferroni 门槛把榜上所有账户当作相互独立；交易方式相近的账户其实是更少的独立下注，门槛会因此降低（Hyperliquid 按我们的粗估约 2.6，是数量级，不是测量）。两种我们都列出。</p>
<p><strong>不是 Deflated Sharpe Ratio。</strong>Bailey 与 López de Prado 的 DSR 用各次尝试之间夏普比率的离散程度来折算尝试次数，并校正偏度和厚尾。我们做的更简单：小样本 t 加上 best-of-N 的 Bonferroni 门槛，只需要知道 N，在尝试之间相关时偏保守。名字里的 Deflator 指给证据打折，不表示实现了 DSR。</p>
<p><strong>回撤读数。</strong>钱包页在 t 旁边显示记录比自己的峰值低多少（峰值以来周收益率之和），以及周均值 m、周方差 s² 与它相同的记录，有多少比例的时间至少处在这么深的回撤里：回撤为 d 时是 exp(−2m(d + 0.5826 s)/s²)。这是带漂移随机游走的平稳回撤分布，加上 Siegmund 针对每周采样一次的修正；不修正的话，夏普为 3 时比例会高估到 1.6 倍。优势是在同一份记录上量的，所以这个读数偏向把回撤判为少见。</p>

<h2 id="yes">0.5 · 这把尺子会说「过」吗？</h2>
<p>一个从来不说「过」的检验是坏的。下面说明每一档结论对应运气的什么水平，以及真实的优势要多少记录才能过线。</p>
<p><strong>单靠运气会出现什么。</strong>一个没有实力、随手挑中的钱包，t ≥ 2 大约 44 次里出现 1 次（2.3%），这一档叫「有希望，未证实」。一池 N 份全都没有实力的记录，其中任何一个过 bar(N) 的概率也约是 2.3%，这一档叫「证据充分」。在按利润排名的榜单上，靠运气到 t = 2 的远不止 44 个里 1 个，因为按利润排名本身偏爱运气好的连胜；<a href="/audits/012-null-board-simulation.html">审计 012</a> 做了模拟：在全期 PnL 榜上，单靠运气前 100 名就有约 15% 到 t ≥ 2，比真实榜单还多，所以那里的「有希望」就是运气；在 30 日 ROI 榜上，运气约 4%，真实榜单有 15–18%。</p>
<p><strong>真实的优势需要什么。</strong>按 t ≈ 夏普 × √年数 加上噪声，真实年化夏普为 S 的交易者，过 Hyperliquid 榜单门槛 {m['hl_bar']:.2f} 的概率：</p>
{B.power_table_html(m['pw'], m['hl_bar'], "zh")}
<p>所以夏普 3（很少有基金能长期保持）大约要 {m['s3']:.1f} 年记录才有一半把握，夏普 2 要约 {m['s2']:.1f} 年。Hyperliquid PnL 前 100 的记录长度中位数是 {m['med']:.1f} 年。假如这些记录每一份的真实夏普都是 3，到现在应该约有 {m['e3']:.0f} 个过线；实际是 {m['strong']} 个。没有人过线，是记录短、又没有被证实的实力时的样子，不说明这道门槛永远过不了。</p>
<p><strong>用赔率表示运气。</strong>页面上的运气同时写成赔率和百分比：一份正态分数为 t 的记录，如果是从一池 N 份全都没有实力的记录里挑出来的，池里任何一个至少走到这么强的概率是 1 − (1 − (1 − Φ(t)))^N。N = 1 时就是普通的单侧尾部概率，t = 2 时是 44 次里 1 次。{B.coin_line(47248, "zh")}</p>
<p><strong>你的挑选范围，决定你的门槛。</strong>钱包页会问你是怎么找到这个钱包的：随手挑中（门槛 2.00）、从 10 个左右的名单里（{m['b10']:.2f}）、从某个前 100 名里（{m['b100']:.2f}），还是从整个榜单里（{m['hl_bar']:.2f}）。只有你知道答案；默认按整个榜单算，因为大多数钱包是这样被找到的。</p>

<h2 id="masters">0.6 · 拿名人战绩校准</h2>
<p>同一把尺子，量一量没人会说是运气的记录。扣掉一个月国债收益后的年收益，对同样扣过的标普 500（含股息）做回归，alpha 的 t 换算成和钱包 t 同一个正态尺度。</p>
<div class="table-wrap"><table class="data compact"><thead><tr><th>记录</th><th>年份</th><th class="r">alpha 的 z</th><th class="r">β</th><th>按 Hyperliquid 门槛（{m['hl_bar']:.2f}）的判决</th></tr></thead><tbody>
<tr><td>文艺复兴大奖章基金，扣费后</td><td>1988–2018</td><td class="r">{M['medallion']['z']:.2f}</td><td class="r">{M['medallion']['beta']:.2f}</td><td>证据充分</td></tr>
<tr><td>伯克希尔·哈撒韦（巴菲特），每股市值</td><td>1965–2025</td><td class="r">{M['brk']['z']:.2f}</td><td class="r">{M['brk']['beta']:.2f}</td><td>随手挑中有证据；未过 4.7 万选 1 的门槛</td></tr>
<tr><td>伯克希尔·哈撒韦，2001 年以后</td><td>2001–2025</td><td class="r">{M['brk_2001']['z']:.2f}</td><td class="r">{M['brk_2001']['beta']:.2f}</td><td>像运气</td></tr>
</tbody></table></div>
<p>所以记录足够出色、足够长的时候，这把尺子会说「过」：大奖章轻松过了「4.7 万选 1」的门槛。随手挑中时，巴菲特的记录是很强的证据：单靠运气做到这样，大约是 {B.luck_odds(M['brk']['z'], 1, lang)[0]}。六十年还没过「4.7 万选 1」的门槛，说明需要的记录有多长；只看最近 25 年，相对指数的超额收益在运气能解释的范围内。被证明本来就需要很长的记录；Hyperliquid 上最老的记录从 2023 年 5 月才开始。</p>
<p><strong>为什么要对比大盘。</strong>如果对零检验，标普 500 指数自己在 1965–2025 年就能到 {B.SP500_RAW_Z:.2f}，过得了门槛：只看绝对收益，会把大盘上涨算成本事。来源：伯克希尔 2025 年致股东信附表；Cornell (2019) 表 1，源自 Zuckerman (2019)，是估计值，不是审计数。脚本：<a href="{B.REPO}/blob/main/tools/masters_calibration.py"><code>tools/masters_calibration.py</code></a>。</p>

<h2 id="btc">0.7 · 钱包对比 BTC</h2>
<p>同样的道理，钱包页也显示扣掉 BTC 涨跌之后的 t：每段周收益拟合成 alpha × 周数 + β × 同期 BTC 收益，按区间长度加权，报告 alpha 的 t 和 β。BTC 价格取 Hyperliquid 的日 K 线。判决暂时仍按未扣的 t，因为冻结队列的读数是按它预先登记的；正式切换会作为一次带日期的方法变更在本页公布。名人「证据排名」一律用对比大盘的版本。</p>

<h2 id="trackers">0.8 · 和聪明钱工具有什么不同</h2>
<p>Hyperdash 的 Copy Score、HyprSwarm 的 ELO、Hashdive 的 Smart Score、Nansen 的标签，回答的是「谁在赚钱、他持有什么」。没有一家报告分数里有多少能用运气解释，也没有一家考虑分数是从几万人里挑出来的。Hyperdash 自己的教程里，一个 30 天记录的钱包 Copy Score 是 96/100；不到 8 周的记录，本站根本不打分。它们告诉你谁在赚钱，我们告诉你那能不能复制。跟单平台按跟单量赚钱，一个说「头部是运气」的分数和它们的生意相反；我们不收被评方的钱。</p>

<h2 id="why-now">0.9 · 为什么是现在</h2>
<p>AI 让一份好看的战绩几乎不花钱就能造出来：一个 agent 一分钟能试 50 组参数、留下最好看的那条曲线；AI 交易 agent、AI 金库、AI 荐股号发布战绩的速度，已经快过任何人核查的速度。这套方法最早量的是 17 篇 LLM 交易论文，没有一篇的干净样本够 48 个月。AI 交易比赛用同一把尺子重新打分（<a href="/audits/006-alpha-arena-season-1.html">Alpha Arena</a>、<a href="/audits/011-recall-perps-competitions.html">Recall</a>、<a href="/leaderboard/">Liquidity Arena 和 AI-Trader</a>）；替人挑交易员、挑金库的 agent，可以先通过 <a href="{P}api/">HTTP 接口和 MCP 服务</a>查证据。</p>

<h2 id="open-book">1 · 开卷月数</h2>
<p>在模型官方公布的训练截止日把回测窗口切开。截止日当月及之前的月份，无法排除被模型见过：模型可能已经知道当时发生了什么。截止日之后的月份才是干净的。</p>
<div class="eq">窗口 2020-01 → 2025-06，截止日 2024-10
66 个月  =  58 个开卷  +  8 个干净</div>
<p>截止日只采用模型提供方自己的文档。没有公布的，我们直说没有，不替它估。截止日越早，结果看起来越好，所以它是最需要出处的那个输入。</p>

<h2 id="clean-months">2 · 需要多少干净月份</h2>
<p>年化夏普为 S 的结果，经过 T 年达到 t = 2，其中 t ≈ S × √T（Lo, 2002）：</p>
<div class="eq">所需月数 = (t / S)² × 12
夏普 2 → 12    夏普 1 → 48    夏普 0.5 → 192</div>
<p>如果干净的那段比这个短，这次回测就是<em>检验力不足</em>：它没有被证明失败，只是没有被证明有效。独立同分布假设让这个数成为下限；收益有自相关时需要更久。</p>

<h2 id="selection">3 · 挑选之后的门槛</h2>
<p>从 N 次尝试里挑出最好的那个结果，就是 N 次抽签的最大值。我们用单侧 Bonferroni 校正抬高门槛，并让只试一次时的门槛正好保持在 t = 2：</p>
<div class="eq">α      = 1 − Φ(2)          ≈ 2.3%，单侧
bar(N) = Φ⁻¹(1 − α / N)
N = 1 → 2.00    N = 41 → 3.26    N = 23,376 → 4.76</div>
<p>Bonferroni 假设各次尝试相互独立。相关的变体（同一个人调的参数网格、用同一个模型的不同队伍）会让它偏保守。我们把这一点写明，而不是换成一个读者无法核对假设的校正；如果测得了有效尝试次数，程序库也接受直接传入。</p>

<h2 id="leaderboards">4 · 排行榜</h2>
<p>每个参赛者取其公开的净值历史，每天保留最后一个值，算日收益率。加密货币榜按一年 365 天年化，股票日历按 252 天。</p>
<div class="eq">夏普 = 日收益率均值 / 日收益率标准差 × √(每年天数)
t    = 夏普 × √(数据年数)</div>
<p>单说「没有人显著」意义不大，所以每个榜单还会给一个日期：如果榜首的真实夏普是 S，它需要多少个月干净的前向记录才能过「N 选 1」的门槛。</p>
<div class="eq">分出赢家所需月数 = (bar(N) / S)² × 12</div>
<p>我们给出 S = 5、S = 2 以及最接近门槛那个参赛者实测夏普下的结果。这些是条件陈述，不是预测。</p>

<h2 id="record">5 · 读的是哪一级记录</h2>
<p>在回测上算出的 t 和在公开账本上算出的 t，算术相同，证据不同。所以每篇评估都写明它实际读到的记录是哪一级。级别看读的是什么，不看交易发生在哪：一个用真钱交易、却只公布自家净值数字的竞技场，按 L3 读。</p>
<table><thead><tr><th>级别</th><th>读到的是什么</th><th>这一级的结论说明不了什么</th></tr></thead><tbody>
<tr><td>L0</td><td>只有宣称，没有公布记录</td><td>任何关于表现的事</td></tr>
<tr><td>L1</td><td>回测：策略是在测试区间上挑出来的，或模型可能见过这段数据</td><td>换成没见过的数据还灵不灵</td></tr>
<tr><td>L2</td><td>实时交易，但用模拟资金</td><td>成交、手续费、滑点和资金规模会吃掉多少</td></tr>
<tr><td>L3</td><td>真钱，数字来自平台或榜单自己的数据库，别人无法重算</td><td>这条序列是否完整、有没有被改过</td></tr>
<tr><td>L4</td><td>真钱，读自公开链上状态，任何人都能重算</td><td>优势能不能持续；门槛照样适用</td></tr>
</tbody></table>
<p>规则：结论只在它所在的那一级成立，对更高的级别什么也说明不了。回测里过了线的因子（L1）还没证明换数据仍然有效；模拟资金竞技场的冠军（L2）还没证明扛得住真实成交。冻结榜单再做前向读数、事先登记检验，是另外两种属性：它们在结果出来之前固定要检验什么，与记录在哪一级无关。Hyperliquid 钱包检查读的是 L4。每篇评估的级别见<a href="/audits/">评估列表</a>（英文）。</p>

<h2 id="principles">原则</h2>
<ul>
 <li>来源公开，并注明抓取日期。数字重新计算，不照抄。</li>
 <li>对模型训练数据，我们最强的说法是「无法排除被见过」，从不说「被污染」。</li>
 <li>缺少某个输入本身就是发现，不是对项目的判决。</li>
 <li>结论写明数字能支持什么、不能支持什么。不判断动机，不给投资建议。</li>
 <li>每个榜单、每个说法用同一条规则，不按曲线打分。</li>
 <li>更正会公开。你觉得哪个数字错了，请<a href="{B.REPO}/issues">提 issue</a>。</li>
</ul>

<h2 id="limits">这套方法不做什么</h2>
<ul>
 <li>它不说任何策略或模型没有实力，只说现有证据还分不清实力和运气。</li>
 <li>它不检测模型内部的泄漏，只划出无法排除泄漏的范围。</li>
 <li>它只用项目或榜单自己公开的东西。</li>
 <li>Hyperliquid 钱包检验统计的是 Hyperliquid 为账户记录的内容：永续和现货，包括 HIP-4 结果合约。HyperEVM 上的活动不在其中。</li>
 <li>判决的单位是一个地址，不是一个交易者。Hyperliquid 的子账户各记各的盈亏，交易者也可能另有链上没有关联的钱包。2026 年 11 月 16 日 PnL 榜前 100 名里，31 个钱包有子账户（共 269 个）；把主账户和子账户合并重算，t 的变化中位数是 +0.01（最大 +0.70），没有任何判决因此改变（<a href="{B.REPO}/blob/main/tools/hl_entity_merge.py"><code>tools/hl_entity_merge.py</code></a>，<a href="{B.REPO}/blob/main/docs/data/hl/entity-merge-2026-11-19.json">数据</a>）。链上没有关联的钱包，无法这样合并。</li>
 <li>钱包检验衡量的是记录里的证据，不是跟单能拿到的回报。跟单者下单更晚、规模不同；持仓越短，延迟的代价越大（一位基金经理举的例子：延迟 15 分钟就损失 20% 盈亏的策略，<a href="https://www.toptradersunplugged.com/podcast/why-investors-keep-getting-trend-following-wrong-ft-patrick-welton/" rel="noopener">来源</a>）。</li>
 <li>尾部提示看的是过去各周的形状。卖尾部风险、又按近期波动率调整仓位的策略，可以在大亏之前、以及缩小仓位后的大亏前后，一直保持正常的形状。</li>
</ul>

<h2 id="other-domains">同一个问题，在其他领域</h2>
<p>这一页背后的问题是：一个来源回答的，是不是你以为它在回答的那个问题。这个问题在交易记录之外也会出现。<a href="https://github.com/Beltran12138/assay">assay</a> 拿它问 LLM 评分器：一个分数测的是不是它名字说的东西？<a href="https://github.com/Beltran12138/agent-tool-interop">agent-tool-interop</a> 拿它问编程 agent：测到的行为属于模型，还是属于背后那条服务路径？几个领域里反复出现的失效，汇总在<a href="https://github.com/Beltran12138/evidence-deflator/blob/main/docs/failure-families.md">失效族</a>（英文）。</p>

<h2 id="reading">延伸阅读</h2>
<p class="small">Lo, “The Statistics of Sharpe Ratios” (2002). Bailey &amp; López de Prado, “The Deflated Sharpe Ratio” (2014). Zhang &amp; Stadie, “Temporal Leakage in LLM Backtesting” (arXiv 2608.02985).</p>
</article>
<aside class="aside">
 <div class="box"><h4>本页</h4><ul><li><a href="#wallet">Hyperliquid 钱包</a></li><li><a href="#yes">会说「过」吗</a></li><li><a href="#masters">名人校准</a></li><li><a href="#btc">对比 BTC</a></li><li><a href="#trackers">和聪明钱工具的区别</a></li><li><a href="#open-book">开卷月数</a></li><li><a href="#clean-months">干净月份</a></li><li><a href="#selection">挑选之后的门槛</a></li><li><a href="#leaderboards">排行榜</a></li><li><a href="#record">记录级别</a></li><li><a href="#principles">原则</a></li><li><a href="#limits">局限</a></li></ul></div>
 <div class="box"><h4>试一试</h4><ul><li><a href="{P}">查一个钱包</a></li><li><a href="/check/">在浏览器里检验回测（英文）</a></li><li><a href="{P}api/">API、MCP 与 Python</a></li></ul></div>
</aside>
</div></main>
""" + footer(B, P)
    return finish(page, lang)


def api_page(B, lang):
    P = LANGS[lang]
    alt = {"en": "/api/", **{k: f"{v}api/" for k, v in LANGS.items()}}
    page = head(B, lang, "API · Evidence Deflator", "在 Python、命令行或任何 MCP 客户端里使用 Evidence Deflator。托管的钱包检验接口免密钥。",
                f"{P}api/", alt) + header(B, P, lang, "api", alt) + f"""
<main class="container article"><div class="split">
<article class="prose">
<div class="eyebrow"><span class="dot"></span>API</div>
<h1 style="margin-top:16px">托管接口、MCP 与 Python</h1>
<p class="lede" style="margin-top:14px">查 Hyperliquid 钱包不用安装任何东西；检验回测的引擎是纯 Python 标准库，不要密钥、不联网、不执行代码。</p>

<h2 id="remote">托管：通过 HTTP 和 MCP 检验钱包</h2>
<p>托管接口读取钱包的公开历史并打分，用的是和<a href="{P}">钱包页面</a>在你浏览器里跑的同一套代码。</p>
<pre class="code solo">curl <span class="s">"https://api.evidencedeflator.com/api/wallet?a=0xADDRESS&amp;picked_from=47153"</span></pre>
<p><code>picked_from</code> 是你从多大的榜单里挑出这个钱包；不传就按「没经过筛选」处理，门槛是 2。</p>
<p>远程 MCP（Streamable HTTP，免密钥）：在 Claude、ChatGPT、Cursor 或任何 MCP 客户端里，把 <code>https://api.evidencedeflator.com/mcp</code> 添加为连接器。它只有一个只读工具 <code>hyperliquid_wallet(address, picked_from)</code>。在 Claude Code 里：</p>
<pre class="code solo">claude mcp add --transport http evidence-deflator https://api.evidencedeflator.com/mcp</pre>
<p>或者安装 Claude Code 插件。它带同一个工具、一个告诉 agent 如何汇报结论的 skill，以及一个给每次回测计数的 hook：</p>
<pre class="code solo">/plugin marketplace add Beltran12138/evidence-deflator
/plugin install evidence-deflator@evidence-deflator</pre>

<h2 id="python">Python</h2>
<div class="btns" style="margin:10px 0 14px"><button class="copy" data-copy="pip install evidence-deflator">$ pip install evidence-deflator <span class="cp">复制</span><span class="ok">已复制</span></button><span class="muted small">Python ≥ 3.8 · MIT</span></div>
<pre class="code solo"><span class="k">from</span> evidence_deflator <span class="k">import</span> effective_window, selection_penalty, months_for_power

w = effective_window(cutoff=<span class="s">"2024-10"</span>, start=<span class="s">"2020-01"</span>, end=<span class="s">"2025-06"</span>, trials=<span class="o">41</span>)
w.open_book_months   <span class="c"># 58  截止日当月及之前的月份</span>
w.effective_months   <span class="c"># 8   干净月份</span>
w.months_required    <span class="c"># 128 夏普 1、41 选 1 时需要的干净月份</span>
w.verdict            <span class="c"># 'underpowered'（检验力不足）</span>
w.to_dict()          <span class="c"># 全部结果，附文字推理</span>

selection_penalty(<span class="o">41</span>).t_adjusted   <span class="c"># 3.26</span>
months_for_power(<span class="o">2.0</span>)               <span class="c"># 12</span></pre>
<p class="small muted">用 <code>cutoff_source=</code> 传入模型提供方的文档链接；不传的话，结果会注明截止日未经核实。测得了尝试之间的相关程度时，传 <code>effective_trials=</code>。</p>

<h2 id="cli">命令行</h2>
<pre class="code solo">git clone {B.REPO}
cd evidence-deflator
python tools/window.py --cutoff 2024-10 --start 2020-01 --end 2025-06
python tools/record.py --start 2026-03 --end 2026-08 --sharpe 3 --trials 4800</pre>

<h2 id="mcp">本地 MCP 服务器</h2>
<p>适用于 Claude、Cursor 等 MCP 客户端，工具包括 <code>knowledge_window</code>、<code>track_record</code>、<code>counterfactual_audit</code>、<code>trace_audit</code> 和 <code>hyperliquid_wallet</code>。</p>
<pre class="code solo">pip install <span class="s">"evidence-deflator[mcp]"</span>

{{
  <span class="s">"mcpServers"</span>: {{
    <span class="s">"evidence-deflator"</span>: {{ <span class="s">"command"</span>: <span class="s">"evidence-deflator-mcp"</span> }}
  }}
}}</pre>

<h2 id="data">数据</h2>
<p>Hyperliquid 每日分数：<a href="/data/hl/latest.json"><code>/data/hl/latest.json</code></a>；冻结名单：<a href="/data/hl/cohort-2026-10-14.json"><code>/data/hl/cohort-2026-10-14.json</code></a>。AI 交易排行榜每期以 JSON 发布，CC BY 4.0：<a href="/leaderboard/2026-10.json"><code>/leaderboard/2026-10.json</code></a>。</p>
</article>
<aside class="aside">
 <div class="box"><h4>本页</h4><ul><li><a href="#remote">托管接口与 MCP</a></li><li><a href="#python">Python</a></li><li><a href="#cli">命令行</a></li><li><a href="#mcp">本地 MCP</a></li><li><a href="#data">数据</a></li></ul></div>
 <div class="box"><h4>链接</h4><ul><li><a href="https://pypi.org/project/evidence-deflator/">PyPI</a></li><li><a href="{B.REPO}">GitHub</a></li><li><a href="{P}method/">方法</a></li></ul></div>
</aside>
</div></main>
""" + footer(B, P)
    return finish(page, lang)


def memo_page(B, lang):
    """/zh-hans/memo/sample/: the sample evidence memo in Chinese, from the same numbers as /memo/sample/."""
    import json, os
    P = LANGS[lang]
    src = "hlp-2026-10-16.json"
    with open(os.path.join(B.DOCS, "data", "memo", src), encoding="utf-8") as f:
        m = json.load(f)
    with open(os.path.join(B.DOCS, "data", "hl", "latest.json"), encoding="utf-8") as f:
        hl = json.load(f)
    sc, v, b = m["score"], m["vault"] or {}, m["bars"]
    kids = set(((v.get("relationship") or {}).get("data") or {}).get("childAddresses") or [])
    on_board = [r for r in hl["boards"]["pnl"]["rows"] if r["address"] in kids]
    kid_list = "、".join(f'#{r["rank"]} {html.escape(r["vault"] or (r["address"][:6] + "…" + r["address"][-4:]))}' for r in on_board)
    cohort = hl.get("cohort") or {}
    a = m["address"]
    yes, no = '<span class="c-pos">过</span>', '<span class="c-accent">没过</span>'
    mm = m["months_more_at_this_sharpe"]["board_independent"]
    alt = {"en": "/memo/sample/", **{k: f"{v2}memo/sample/" for k, v2 in LANGS.items()}}
    page = head(B, lang, "评估报告样例 · Hyperliquidity Provider (HLP) · Evidence Deflator",
                "一页证据评估报告长什么样：以 Hyperliquid 全期 PnL 榜上最强的记录 HLP 金库为例。",
                f"{P}memo/sample/", alt) + header(B, P, lang, "memo", alt) + f"""
<main><div class="container doc" style="max-width:820px;padding-block:56px 72px">
 <div class="eyebrow"><span class="dot"></span>评估报告样例 · {m['fetched'][:10]}</div>
 <h1 style="margin-top:14px">Hyperliquidity Provider（HLP）</h1>
 <p class="muted small mono" style="margin-top:10px">金库 <a href="{P}?a={a}">{a}</a> · 数据来自 api.hyperliquid.xyz，读取于 {m['fetched'].replace('T', ' ').replace('+00:00', ' UTC')} · <a href="/data/memo/{src}">原始数字</a></p>

 <div class="example-result" style="max-width:none;margin-top:28px;cursor:default">
  <span class="eyebrow">问题</span>
  <span class="ex-say" style="margin-top:8px">一位存款人在看 HLP，因为它是 Hyperliquid 全期 PnL 榜上最强的记录。这份记录里有多少算得上证据？</span>
  <span class="ex-head" style="margin-top:16px"><b>简短回答</b><span class="tag tag-amber">有希望，未证实</span></span>
  <span class="ex-say">如果是随手挑中的，这个强度够了：{sc['weeks']:.0f} 周记录，t = {sc['t']:.2f}。但它是从 {m['board_n']:,} 个账户里挑出来的第一名，门槛是 {b['board_independent']:.2f}，还不够；按它自己 {sc['sharpe']:.2f} 的夏普比率，大约还要 {mm:.0f} 个月。而且它反映的不是某个交易员的本事：这是交易所自己的金库，收入来自做市、清算和平台手续费。</span>
 </div>

 <h2 style="margin-top:44px">一、这份记录是什么</h2>
 <ul>
  <li>Hyperliquid 上的一个金库，Hyperliquid 的官方描述是：“{html.escape(v.get('description') or '')}” 目前{'开放' if v.get('allow_deposits') else '不开放'}存款。管理人自己持有 {100 * (v.get('leader_fraction') or 0):.2f}%，从存款人的盈利里抽 {100 * (v.get('leader_commission') or 0):.0f}%。</li>
  <li>它下面有 {len(kids)} 个子金库，其中 {len(on_board)} 个也在全期 PnL 前 100 名里（{kid_list}），所以那张榜把同一个业务算了 {len(on_board) + 1} 次。</li>
  <li>历史从 {m['history_from']} 到 {m['history_to']}：{sc['intervals']} 个计分区间，共 {sc['weeks']:.1f} 周。Hyperliquid 历史里没有新数据点的周，并入下一个区间，不记为零收益。</li>
  <li>覆盖范围：HLP 在 HyperCore 上交易，全部盈亏都在 Hyperliquid 记录里；钱包页提到的 HyperEVM 缺口对它不适用。充值和提现只改变账户价值，不改变盈亏。</li>
 </ul>

 <h2 style="margin-top:36px">二、数字</h2>
 <div class="table-wrap"><table class="data memo-table">
  <thead><tr><th>指标</th><th class="r">数值</th><th>解读</th></tr></thead>
  <tbody>
   <tr><td>t（Student t，有效自由度 {sc['dof']:.0f}）</td><td class="r mono">{sc['t']:.2f}</td><td>年化夏普 {sc['sharpe']:.2f} × √{sc['weeks'] / 52:.1f} 年，已按记录长度校正</td></tr>
   <tr><td>随手挑中时的门槛</td><td class="r mono">{b['single']:.2f}</td><td>{yes if m['clears']['single'] else no}</td></tr>
   <tr><td>{m['board_n']:,} 选 1 的门槛（账户视为相互独立）</td><td class="r mono">{b['board_independent']:.2f}</td><td>{yes if m['clears']['board_independent'] else no}；按当前夏普大约还要 {mm:.0f} 个月</td></tr>
   <tr><td>同一门槛，粗略考虑交易方式相近的账户</td><td class="r mono">≈&nbsp;{b['board_correlated_rough']:.1f}</td><td>{yes if m['clears']['board_correlated_rough'] else no}；这是数量级，不是测量值</td></tr>
  </tbody></table></div>

 <h2 style="margin-top:36px">三、t 看不到什么</h2>
 <ul>
  <li><strong>记录的形状。</strong>{100 * m['weeks_positive_share']:.0f}% 的区间是正收益。最差的三个区间分别是 {'、'.join(f'{100 * x:.1f}%' for x in m['worst_weeks'])}；按区间复利计算，最深回撤 {abs(100 * m['max_drawdown_compounded']):.1f}%。偏度 {m['skew']:+.1f}：最大的波动是盈利。至少到目前为止，这不是「赚小钱、亏大钱」的形状。</li>
  <li><strong>还没发生的尾部。</strong>接手被清算仓位的金库，在价格跳空时站在对手方。它可能遭遇的最坏情况，不一定出现在这 {sc['weeks'] / 52:.1f} 年的历史里，t 也无法给它定价。</li>
  <li><strong>收益从哪里来。</strong>手续费和清算收入来自交易所自身的业务。对存款人来说，问题与其说是有没有人有本事，不如说是这笔收入能不能持续、条件是什么。</li>
 </ul>

 <h2 style="margin-top:36px">四、什么会改变结论</h2>
 <ul>
  <li>更长的记录：夏普保持 {sc['sharpe']:.2f} 不变的话，大约再过 {mm:.0f} 个月能过 {m['board_n']:,} 选 1 的门槛。</li>
  <li>前向记录：HLP 是 {cohort.get('frozen_at', '')[:10]} 冻结的 {cohort.get('members', 200)} 个钱包之一。冻结之后的记录从 {cohort.get('first_readings', '')} 起每天公布分数。</li>
  <li>一次明显深于目前 {abs(100 * m['max_drawdown_compounded']):.1f}% 的回撤，那会暴露上面说的尾部风险。</li>
 </ul>

 <h2 style="margin-top:36px">五、方法与复现</h2>
 <p>和<a href="{P}?a={a}">钱包检验</a>用的是同一个估计方法，定义见<a href="{P}method/">方法</a>页。复现：在<a href="{B.REPO}">仓库</a>里运行 <code>python tools/memo_sample.py {a} out.json --board-n {m['board_n']}</code>。</p>
 <p class="muted small" style="margin-top:28px;border-top:1px solid var(--rule);padding-top:16px">本页用一份公开记录展示一页证据评估报告的格式，不构成投资建议。HLP 没有参与，也没有付费；我们从不收被评估一方的钱。想为你正在考虑的地址要一份？<a href="{B.ISSUE_AUDIT}">在 GitHub 上提出</a>。</p>
</div></main>
""" + footer(B, P)
    return finish(page, lang)


NEEDS_ZH = {"Peter Lynch": ("彼得·林奇", "富达麦哲伦基金，1977–1990", "价格数据在 1987 年以前漏算了基金分红，需要富达公布的逐年收益"),
            "John Neff": ("约翰·聂夫", "先锋温莎基金，1964–1995", "价格数据有同样的缺口，需要先锋公布的逐年收益"),
            "George Soros": ("索罗斯", "量子基金", "没有公开完整的逐年收益，只有零散年份"),
            "Peter Thiel": ("彼得·蒂尔", "Clarium Capital、Founders Fund", "没有公开的收益序列"),
            "Duan Yongping (段永平)": ("段永平", "H&H International", "只有持仓披露（13F）；按持仓重建组合的估算在计划中"),
            "Michael Burry": ("迈克尔·伯里", "Scion Asset Management", "只有持仓披露（13F）；按持仓重建组合的估算在计划中"),
            "Stanley Druckenmiller": ("德鲁肯米勒", "Duquesne Family Office", "只有持仓披露（13F）；按持仓重建组合的估算在计划中"),
            "Li Lu (李录)": ("李录", "喜马拉雅资本", "只有持仓披露（13F）；按持仓重建组合的估算在计划中"),
            "Leopold Aschenbrenner": ("Leopold Aschenbrenner", "Situational Awareness LP", "13F 申报价值大部分是期权，按持仓估算算不了；收益来自媒体报道，没有公开"),
            "Ray Dalio": ("达利欧", "桥水 Pure Alpha", "私募；公开的全天候 ETF 太新")}


def ranking_page(B, lang):
    P = LANGS[lang]
    d = B.ranking_data()
    by = {r["id"]: r for r in d["rows"]}
    strong = [r for r in d["rows"] if r.get("verdict") == "clears_board"]
    nd = "".join(f'<li><b>{NEEDS_ZH.get(x["who"], (x["who"],))[0]}</b>，{NEEDS_ZH.get(x["who"], (0, x["record"]))[1]}：{NEEDS_ZH.get(x["who"], (0, 0, x["why"]))[2]}。</li>' for x in d["needs_data"])
    ck = d["checks"]
    n_scored = sum(1 for r in d["rows"] if r.get("z") is not None)
    alt = {"en": "/ranking/", **{k: f"{v}ranking/" for k, v in LANGS.items()}}
    page = head(B, lang, "证据排名 · Evidence Deflator", "巴菲特、西蒙斯、Cathie Wood、阿克曼、知名 13F 投资人、Polymarket 法国巨鲸和 Hyperliquid 证据最强的钱包，先扣掉各自的大盘，再用同一把尺子量运气。",
                f"{P}ranking/", alt) + header(B, P, lang, "ranking", alt) + f"""
<main class="container" style="padding-block:48px">
<div class="eyebrow"><span class="dot"></span>证据排名 · 生成于 {d['built'][:10]}</div>
<h1 style="margin-top:16px">名人战绩，和钱包用同一把尺子量</h1>
<p class="lede" style="margin-top:14px">巴菲特、西蒙斯、Cathie Wood、阿克曼、知名 13F 投资人、Polymarket 的法国巨鲸，以及 Hyperliquid 上证据最强的钱包：每一份记录先扣掉它所在市场的涨跌，再看运气能不能解释。随手挑中的记录，z ≥ 2 就够；像名人战绩这样从 {d['bar_n']:,} 个里挑出来的，要过 {d['bar']:.2f}。</p>
<div class="stats" style="margin:22px 0 10px">
 <div><b class="c-accent">{len(strong)}</b><span>份记录过了 {d['bar']:.2f}：{'、'.join((B.RANK_ZH.get(r['id']) or (r['name'],))[0] for r in strong) or '没有'}</span></div>
 <div><b>{by['brk']['z']:.2f}</b><span>伯克希尔 {by['brk']['years']:.0f} 年，对比标普 500；2001 年以后是 {by['brk_2001']['z']:.2f}</span></div>
 <div><b>{n_scored}</b><span>份记录已打分；另有 {len(d['needs_data'])} 位名人没有可以打分的公开收益序列</span></div>
</div>
{B.rank_plot_html(d, lang)}
<p style="margin:6px 0 14px"><b>长度已经算在 z 里。</b>记录越短，要到同样的 z，单位风险的收益就得越高；所以 3 年的金库 {next(r['z'] for r in d['rows'] if r['id'].startswith('hl_') and r['name'].startswith('Hyperliquidity')):.1f} 和巴菲特 61 年的 {by['brk']['z']:.1f} 在同一把尺子上：金库的收益稳得多，所以短记录也能走到这个分数。z 说不了优势能不能持续；61 年的记录经历过的市场环境，3 年的记录还没遇到过。比较两行之前，先看长度那一列。「运气，随手挑中」是指没看任何排名、随手挑中一份记录时，没有实力也能做到这么强的概率；如果是从 {d['bar_n']:,} 个里挑第一，低于 {d['bar']:.2f} 的记录靠运气本来就会出现，所以只有一行过线。</p>
{B.ranking_table(d, lang, P)}
<p class="muted small" style="margin-top:10px">z 是扣掉大盘之后的证据：美股和基金对比标普 500（含股息），钱包对比 BTC，Polymarket 对比每一份的买入价。钱包这几行同时列出钱包判决目前使用的未扣 t。「运气」是完全没有实力的情况下，一份记录走到这么强的概率：分别按随手挑中、以及从 {d['bar_n']:,} 个里挑第一来算。数据：<a href="/data/ranking/latest.json">latest.json</a>。</p>

<div class="prose narrow" style="margin-top:34px">
<h2 id="missing">有名，但不在榜上</h2>
<ul>{nd}</ul>
<p><b>13F 估算。</b>对只公布季度持仓的投资人，榜单用每一份 13F 重建美股多头组合，持有到下一个季度末。每一行都标明是估算：13F 不披露空头、杠杆、现金、非美股持仓和季度内的买卖；主要是期权的组合不放进来。</p>
<h2 id="how">怎么算的</h2>
<ul>
 <li><b>扣掉大盘。</b>每份记录的收益对它的基准做回归，z 是 alpha 的 t 换到正态尺度上（自由度 n − 2 的 Student t），和钱包的 t 是同一把尺子。如果改成对零检验，标普 500 指数自己在 1965–2025 年就能到 {B.SP500_RAW_Z:.2f}。</li>
 <li><b>来源。</b>伯克希尔：2025 年致股东信的逐年表。大奖章：Cornell (2019) 表 1，源自 Zuckerman (2019)，是估计值，不是审计数。其他美股和基金：Yahoo Finance 复权收盘价，按月，换算成美元，从 1988 年起。钱包：Hyperliquid 公开接口。Polymarket：审计 008。</li>
 <li><b>核对。</b>伯克希尔的价格数据和股东信的逐年数字，{ck['brk_feed_vs_letter']['years']} 年里最大相差 {ck['brk_feed_vs_letter']['max_abs_diff_pp']:.2f} 个百分点；标普 500 指数基金从 1988 年起和股东信的标普一栏每年最多相差 {ck['vfinx_vs_letter_sp500']['max_abs_diff_pp']:.2f} 个百分点。1987 年以前的价格数据漏算了基金分红，所以所有序列都不早于 1988 年。</li>
 <li><b>幸存者。</b>价格数据里只有今天还在的基金，所以美股和基金这几行偏向幸存者。</li>
 <li><b>写谁的名字。</b>每一行写的是公众把这份记录和谁联系在一起；经理中途接手或提前离开的，那一行会注明。</li>
</ul>
<p class="muted small">脚本：<a href="{B.REPO}/blob/main/tools/build_ranking.py"><code>tools/build_ranking.py</code></a>。不构成投资建议。</p>
</div>
</main>
""" + footer(B, P)
    return finish(page, lang)


def claim_page(B, lang):
    P = LANGS[lang]
    alt = {"en": "/claim/", **{k: f"{v}claim/" for k, v in LANGS.items()}}
    page = head(B, lang, "宣称检验 · Evidence Deflator", "贴一段推文、路演或基金宣传页里的业绩宣称，看读出来的数字、它能承载多少证据、还缺什么。",
                f"{P}claim/", alt) + header(B, P, lang, "", alt) + "<main>" + B.claim_main(lang).replace("/zh-hans/api/", f"{P}api/") + "</main>" + footer(B, P)
    return finish(page, lang)


def record_page(B, lang):
    P = LANGS[lang]
    d = B.record_data()
    pt, hl = d["calls"]
    st = {"pending": ("tag-grey", "待读"), "overdue": ("tag-red", "逾期：读数还没公布"), "done": ("tag-green", "已读")}
    status = lambda c: f'<span class="tag {st[c["status"]][0]}">{st[c["status"]][1]}</span>'
    when = lambda x: x.replace("T", " ").replace("Z", " UTC")
    frozen = "".join(f'<tr><td>{"Hyperliquid 前向队列" if f["what"] == "hl" else "Papertrade 全期榜单"}</td><td class="r">{f["n"]:,}</td>'
                     f'<td class="mono">{when(f["at"])}</td><td class="mono" style="white-space:normal;overflow-wrap:anywhere"><a href="{f["file"]}">{html.escape(f["file"].rsplit("/", 1)[1])}</a><br>sha256 {f["sha256"]}</td></tr>' for f in d["frozen"])
    chain = "".join(f'<tr><td class="mono">{o["date"]}</td><td>{"以太坊" if o["chain"] == "Ethereum" else o["chain"]}</td><td>{o["agent"]}</td><td class="r">{o["t"]}</td><td>{o["tag"]}</td>'
                    f'<td class="mono" style="white-space:normal;overflow-wrap:anywhere"><a href="{o["url"]}{o["tx"]}" rel="noopener">{o["tx"][:10]}…{o["tx"][-6:]}</a></td></tr>' for o in d["onchain"])
    alt = {"en": "/record/", **{k: f"{v}record/" for k, v in LANGS.items()}}
    page = head(B, lang, "我们的记分 · Evidence Deflator", "Evidence Deflator 做过的每一个前向判断：在任何结果出现之前，写下日期和「什么结果算我们错」。",
                f"{P}record/", alt) + header(B, P, lang, "", alt) + f"""
<main class="container article narrow prose">
<div class="eyebrow"><span class="dot"></span>我们的记分 · 生成于 {d['today']}</div>
<h1 style="margin-top:16px">我们也在被考核</h1>
<p class="lede" style="margin-top:14px">给别人的战绩打分的工具，自己也该有一份记录。下面每一个判断，都在任何结果出现之前写下了日期，以及什么结果算我们错。每次读数都在这里公布，不论结果如何。读数日期过了还没填结果，会显示为逾期。</p>

<h2 id="calls">可检验的判断</h2>

<h3 id="papertrade">1 · Papertrade 排行榜预测不了之后的表现 {status(pt)}</h3>
<p><b>写下</b>于 2026-10-16，在冻结之前（先提交 commit <code>{pt['written_commit']}</code>，再提交冻结文件）。<b>冻结</b>于 {when(pt['frozen'])}。<b>读数</b>：2026-10-23（中期）和 2026-10-30（主读数）。</p>
<p><b>什么结果算我们错：</b>2026-10-30 读数时，24 小时 PnL 前 100 名在「冻结后赚钱的钱包比例」上，比用随机种子抽出的对照组高出 15 个百分点以上，并且中位数大于零。那就说明这个榜单有信息量，我们会照实说。冻结后仍在交易的钱包不足 30 个，算「数据不够」，不算结果。全文：<a href="{pt['prereg']}">PREREG.md</a>（英文）· <a href="{pt['audit']}">审计 010</a>（英文）。</p>

<h3 id="hl-cohort">2 · Hyperliquid 榜单头部几乎没有前向实力 {status(hl)}</h3>
<p><b>冻结</b>于 {when(hl['frozen'])}：当天全期 PnL 和 30 日 ROI 两个前 100 名单上的每一个地址，共 {d['cohort']['members']} 个钱包，只按冻结之后的表现打分。<b>读数</b>：2026-12-09，这是钱包最早能在冻结后攒满 8 周记录的日子。</p>
<p><b>写下</b>于 2026-10-18。名单和规则是 2026-10-14 冻结的，但当时没有写下「什么结果算我们错」；这里补写，晚了四天，仍在任何钱包能被打分之前。</p>
<p><b>什么结果算我们错：</b>冻结后记录满 8 周的钱包里，到 2026-12-09 读数时，超过 10% 在这段记录上达到 t ≥ 2。单靠运气约 2.3%；假如其中多数人的真实夏普是 3，大约五个里有一个能到（正态近似；小样本校正会让它略低）。超过 10% 就说明这些榜单挑出的实力比我们说的多，我们会照实说。同时报告、不设及格线：冻结前「有希望」（t ≥ 2）的钱包和其余钱包相比，冻结后 t 大于零的比例。满 8 周的钱包不足 30 个，算「数据不够」，读数推迟到 2027-01-06。</p>

<h3 id="hl-ordering">3 · 我们的分数能给同一批钱包排序 {status(hl)}</h3>
<p><b>写下</b>于 2026-10-20，冻结后第六天，任何钱包都还没攒满冻结后 8 周记录。名单和读数日与第 2 条相同。第 2 条问榜单有没有实力；这一条问我们自己的分数能不能分出好钱包和差钱包——拿它当放钱的关口，前提就是这一点。</p>
<p><b>什么结果算我们错：</b>每个钱包冻结前的 t 与冻结后的 t 的秩相关系数小于或等于零。那样我们就不再说这个分数可以用来决定放不放钱。只有相关系数大于零、且 95% 区间（按钱包重抽样）不含零，才算我们对；介于两者之间算「看不出来」。同时报告：冻结前按利润排名与冻结后 t 的相关系数，以及两者之差；只有差值的区间不含零才说「比按利润排名强」（<a href="/data/hl/retro/RESULTS.md">回溯检验</a>没过这一关，英文）。全文：<a href="/data/hl/COHORT_PREREG_ORDERING.md">COHORT_PREREG_ORDERING.md</a>（英文）。</p>

<h2 id="frozen">我们冻结的名单</h2>
<p>每个文件连同完整修改历史都在仓库里，冻结之后的任何改动都会出现在 git 记录里，哈希值也会对不上。</p>
<div class="table-wrap"><table class="data"><thead><tr><th>名单</th><th class="r">条目</th><th>冻结时间</th><th>文件和 sha256</th></tr></thead><tbody>{frozen}</tbody></table></div>

<h2 id="onchain">改不了的读数</h2>
<p>从项目唯一的反馈地址 <code>0xF02cF39d6b91Ac62B1D21d0F1C39335118c1F9A1</code> 写进 ERC-8004 声誉注册表。这些是读数，不是预测：agent 注册以来那段记录的 t。<a href="/data/erc8004/README.md">怎么生成的</a>（英文）。</p>
<div class="table-wrap"><table class="data"><thead><tr><th>日期</th><th>链</th><th>Agent</th><th class="r">t</th><th>字段</th><th>交易</th></tr></thead><tbody>{chain}</tbody></table></div>

<h2 id="errors">错误</h2>
<p>站上每个数字都由仓库里的脚本重新计算，每个已发布页面的改动都在 git 历史里。觉得哪个数字错了，请<a href="{B.REPO}/issues/new?title=Wrong%20number%3A%20">提一个 issue</a>，写明页面和数字；更正会公开进行，并在这里列出日期和 commit。到目前为止的更正：无。这份清单是手工维护的；<a href="{B.REPO}/issues?q=is%3Aissue">所有提过的 issue</a> 都是公开的，可以对照核查。</p>
</main>
""" + footer(B, P)
    return finish(page, lang)


def agent_page(B, lang):
    P = LANGS[lang]
    ex = B.AGENT_EXAMPLE
    T = {"loc": "zh-CN", "bar": "{N} 次里挑最好的，门槛", "clears": "过了这么多次尝试的门槛",
         "single": "如果只试了这一次算过；作为这么多次里最好的，不算", "luck": "在这么多次尝试里，运气就能做到",
         "need": "在这个长度上，这么多次里最好的那个需要年化夏普 {S}。",
         "more": "按它自己的夏普，还要再跑约 {Y} 年。"}
    if lang == "zh-Hant":
        T = {k: hant(v) for k, v in T.items()}
        T["loc"] = "zh-HK"
    alt = B.AGENT_ALT
    page = head(B, lang, "给 AI 交易 agent · Evidence Deflator",
                "你的 agent 跑了 N 次回测，报告了最好的那个。把尝试次数算进去，还剩多少证据？计算器、真实案例，以及从 agent 自己的日志里数出尝试次数的工具。",
                f"{P}agent/", alt) + header(B, P, lang, "agent", alt) + f"""
<main class="container article narrow prose">
<div class="eyebrow"><span class="dot"></span>给 AI 交易 agent</div>
<h1 style="margin-top:16px">你的 agent 跑了 N 次回测，最好的那个还值多少？</h1>
<p class="lede" style="margin-top:14px">一个替你找策略的 agent，会报告它找到的最好结果。背后试了多少次，是报告里唯一不写的事实。而在 agent 的循环里，这恰好是唯一能从日志里数出来、不用靠谁记的事实，所以「挑了最好的」这层校正，不再取决于任何人的记性。</p>

<form class="wcheck" id="acalc" autocomplete="off" style="margin-top:22px">
 <label class="small" style="flex:1 1 160px">尝试次数<input name="n" type="number" min="1" step="1" value="200" style="width:100%"></label>
 <label class="small" style="flex:1 1 160px">最好结果的年化夏普<input name="s" type="number" min="0" step="0.01" value="2" style="width:100%"></label>
 <label class="small" style="flex:1 1 160px">回测年数<input name="y" type="number" min="0.1" step="0.01" value="2" style="width:100%"></label>
</form>
<div id="aout" aria-live="polite" style="margin-top:10px"></div>
<p class="small muted"><button type="button" class="copy" id="aex">载入真实案例</button> 中金的因子挖掘 loop：测试了 {ex['tries']:,} 个候选，最好的单个因子在 {ex['years']} 年里夏普 {ex['sharpe']}。<a href="{ex['audit']}">审计 014</a>（英文）。</p>

<h2 id="how">怎么算</h2>
<p>t = 夏普 × √年数。随手挑的一个结果，要 t ≥ 2。从 N 次尝试里挑出的最好结果，门槛是「N 次里单靠运气、有人到达的概率低于 2.3%」的那个 t，所以门槛随 N 升高：69 次约 3.4，16,939 次约 4.7。彼此相似的尝试，独立机会比次数少，所以这个门槛偏严；而结果最多和这个次数一样诚实。<a href="{P}method/">方法</a>。</p>

<h2 id="count">别问次数，去数次数</h2>
<ul>
 <li><b>Claude Code 插件。</b>一个 hook 看到 agent 运行的每一条回测命令，记下本次会话的次数，并在上下文里告诉 agent：现在最好的结果要过多少。<code>/plugin marketplace add Beltran12138/evidence-deflator</code>，然后 <code>/plugin install evidence-deflator@evidence-deflator</code>。</li>
 <li><b>任何 agent 的日志。</b><code>tools/trace_audit.py</code> 读 Claude Code 或 Codex 的会话日志，按你给的每一种定义（脚本运行、假设、判决行）分别计数。几种计数常常差一个数量级，它报告的是这个差距，而不是一个数。它还会检查：留作最后检验的数据，是不是在写下计划之前就被打开过。</li>
 <li><b>次数从哪来。</b>Python 包把来源和数字放在一起：人自己报的、按参数网格算的、还是从日志里读的。只有最后一种能核对。</li>
</ul>

<h2 id="window">另外两个输入：时间窗和训练截止日</h2>
<p>语言模型在它训练截止日之前的月份上跑回测，无法排除模型已经读到过当时发生了什么。只有截止日之后的月份是干净的。<a href="/check/">检验一个回测</a>（英文）会帮你切分时间窗。</p>

<h2 id="pick">给挑交易员的 agent</h2>
<p>准备跟单某个交易员或金库的 agent，可以先问一句：托管的 MCP 工具 <code>hyperliquid_wallet(address, picked_from)</code> 和 JSON 接口，给出和<a href="{P}">查钱包</a>页面一样的结论，并带一个 <code>clears_bar</code> 字段，方便按固定规则判断。<a href="{P}api/">API 与 MCP</a>。</p>
<p>要当关口用，Python 包可以把结论变成「放行 / 拒绝」：<code>python -m hl_wallet 0x地址 --picked-from N --gate</code> 只对「按挑选方式过了门槛」的记录返回 0；记录太短、算不出来的一律拒绝，也就是「看不出来」等于额度为零。</p>

<h2 id="registry">事先登记</h2>
<p>回头找出来的记录，都是挑过的。把 agent 的钱包登记下来，之后的表现才算数，时间由 GitHub 记录，不论结果如何都公开列出。<a href="/registry/">前向登记表</a>（英文）。</p>

<h2 id="not">它不做什么</h2>
<p>它不判断一个策略有没有道理，不替你跑回测，也不让语言模型打分：每个结论都是你能核对的算术。在短时间窗里，t 衡量的是稳定性，不是还没发生的那次亏损。</p>
</main>
""" + footer(B, P, B.agent_calc_js(T))
    return finish(page, lang)


def build(B):
    import json, os
    with open(os.path.join(B.DOCS, "data", "hl", "latest.json"), encoding="utf-8") as f:
        hl = json.load(f)
    for lang, P in LANGS.items():
        B.write(f"{P.strip('/')}/index.html", wallet_page(B, hl, lang))
        B.write(f"{P.strip('/')}/method/index.html", method_page(B, lang))
        B.write(f"{P.strip('/')}/api/index.html", api_page(B, lang))
        B.write(f"{P.strip('/')}/agent/index.html", agent_page(B, lang))
        B.write(f"{P.strip('/')}/memo/sample/index.html", memo_page(B, lang))
        B.write(f"{P.strip('/')}/record/index.html", record_page(B, lang))
        B.write(f"{P.strip('/')}/ranking/index.html", ranking_page(B, lang))
        B.write(f"{P.strip('/')}/claim/index.html", claim_page(B, lang))
        for rel, page in question_pages(B, hl, lang):
            B.write(rel, page)
