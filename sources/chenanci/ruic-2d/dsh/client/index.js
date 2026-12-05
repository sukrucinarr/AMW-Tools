/**
 * dsh-ruic2d-panel — client bundle.
 *
 * Registers one right-Sidebar tab kind (`ruic2d`) whose body is an iframe on
 * the local RuiC-2D editor (http://127.0.0.1:8796). The module id must equal
 * the bundle row name in the profile's package.json.
 *
 * No camera/microphone involvement: the pane is for editing rigs, importing
 * voice files and previewing. Live tracking still belongs to a real browser.
 */
;(function () {
  var TARGET = 'http://127.0.0.1:8796/'
  var TAB_ID = 'dsh-ruic2d-panel'
  var TAB_KIND = 'ruic2d'
  var SLOW_MS = 6000

  var CSS = [
    '.r2d-root{height:100%;min-height:0;flex:auto;display:flex;flex-direction:column;position:relative;background:#0f1015}',
    '.r2d-frame{border:0;flex:auto;width:100%;min-height:0;display:block;background:#fff}',
    '.r2d-hint{position:absolute;inset:0;display:flex;flex-direction:column;align-items:center;justify-content:center;gap:10px;padding:28px;text-align:center;color:#c9cbd6;font:13px/1.65 system-ui,-apple-system,"Segoe UI",sans-serif;background:#12131a}',
    '.r2d-hint b{font-size:13px;font-weight:600;color:#e8eaf2}',
    '.r2d-hint code{font:12px ui-monospace,Consolas,monospace;color:#9fd0ff}',
    '.r2d-hint p{margin:0;max-width:34em;opacity:.75}',
    '.r2d-btn{font:12px system-ui,sans-serif;padding:6px 14px;border-radius:8px;border:1px solid #3a3d4a;background:#1c1e26;color:#e6e8f0;cursor:pointer}',
    '.r2d-btn:hover{background:#252836}'
  ].join('')

  function ensureCss() {
    if (typeof document === 'undefined') return
    var tagId = 'dsh-ruic2d-panel/panel.css'
    if (document.querySelector('style[data-plugin-css="' + tagId + '"]') !== null) return
    var tag = document.createElement('style')
    tag.dataset.plugin = 'dsh-ruic2d-panel'
    tag.dataset.pluginCss = tagId
    tag.textContent = CSS
    document.head.appendChild(tag)
  }

  window.__ModuleLoader__.load({
    id: 'dsh-ruic2d-panel',
    factory: function (require) {
      var react = require('react')
      var h = react.createElement

      /** The tab body: full-bleed iframe plus a "server not running" hint. */
      function Panel() {
        var phaseState = react.useState('loading')
        var phase = phaseState[0]
        var setPhase = phaseState[1]
        var epochState = react.useState(0)
        var epoch = epochState[0]
        var setEpoch = epochState[1]

        react.useEffect(function () {
          setPhase('loading')
          var timer = setTimeout(function () {
            setPhase(function (current) { return current === 'loading' ? 'slow' : current })
          }, SLOW_MS)
          return function () { clearTimeout(timer) }
        }, [epoch])

        var frame = h('iframe', {
          key: epoch,
          className: 'r2d-frame',
          src: TARGET,
          title: 'RuiC-2D',
          allow: 'microphone; camera; autoplay; clipboard-read; clipboard-write',
          referrerPolicy: 'no-referrer',
          onLoad: function () { setPhase('ok') }
        })

        if (phase !== 'slow') return h('div', { className: 'r2d-root' }, frame)

        return h('div', { className: 'r2d-root' }, frame, h('div', { className: 'r2d-hint' },
          h('b', null, '连不上 RuiC-2D 服务'),
          h('p', null, '这个标签页只是把本机页面嵌进来；服务得先跑起来。'),
          h('p', null, '双击仓库里的 ', h('code', null, '启动RuiC-2D.cmd'), '，看到 ',
            h('code', null, 'http://127.0.0.1:8796'), ' 之后再点重试。'),
          h('button', {
            type: 'button',
            className: 'r2d-btn',
            onClick: function () { setEpoch(function (n) { return n + 1 }) }
          }, '重试')
        ))
      }

      var exports = { inject: ['slots', 'sidebarRightTabs'] }
      Object.defineProperty(exports, Symbol.toStringTag, { value: 'Module' })

      exports.apply = function (ctx) {
        try { ensureCss() } catch (e) { /* styling is best-effort */ }

        try {
          ctx.effect(function () {
            return ctx.sidebarRightTabs.register({
              id: TAB_ID,
              kind: TAB_KIND,
              priority: 'extension',
              keepMounted: true,
              title: function () { return 'RuiC-2D' },
              guide: [{
                id: 'open',
                order: 25,
                title: function () { return 'RuiC-2D' },
                description: function () { return '单图 2D 虚拟形象编辑器' }
              }]
            })
          }, 'dsh-ruic2d-panel: tab type')
        } catch (e) {
          console.error('[dsh-ruic2d-panel] tab type registration failed', e)
        }

        try {
          ctx.effect(function () {
            return ctx.slots.inject('sidebar.right.pane.tab', function () {
              return ctx.slots.register({
                name: 'sidebar.right.pane.tab',
                key: TAB_ID
              }, Panel)
            })
          }, 'dsh-ruic2d-panel: tab body')
        } catch (e) {
          console.error('[dsh-ruic2d-panel] body registration failed', e)
        }
      }

      return exports
    }
  })
})()
