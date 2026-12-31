// Hello YdStore —— YdStore 开发者模板首页（逻辑分辨率 936x280，横屏）
// 提示：页面是 ES module，必须以 export { _exports as default } 结尾。
var script = {
  name: "hello-ydstore-index",
  data() {
    return {
      clicks: 0,
      countText: "CLICKS 000"
    };
  },
  methods: {
    // 按钮点击：data 里的字段变化后 Falcon 会自动重渲染（调用 render）
    tapMe() {
      this.clicks = this.clicks + 1;
      this.countText = "CLICKS " + ("00" + this.clicks).slice(-3);
      try { console.warn("HELLO_YD clicks=" + this.clicks); } catch (e) {}
    }
  }
};

// 样式表：类名 -> CSS 风格对象（数字/颜色/布局都写在这里，单位 px）
var style_0 = { "_": {
  "hw-root": { "width": "936px", "height": "280px", "flexDirection": "row", "alignItems": "center",
    "backgroundColor": "#0b1018", "paddingLeft": "40px", "paddingRight": "40px", "boxSizing": "border-box" },
  "hw-bar": { "width": "8px", "height": "150px", "borderRadius": "4px", "backgroundColor": "#d0bcff", "marginRight": "24px" },
  "hw-col": { "flex": 1, "flexDirection": "column", "justifyContent": "center" },
  "hw-title": { "color": "#ffffff", "fontSize": "54px", "fontWeight": "700", "lineHeight": "64px" },
  "hw-sub": { "color": "#9aa7b8", "fontSize": "20px", "lineHeight": "30px", "marginTop": "6px" },
  "hw-row": { "flexDirection": "row", "alignItems": "center", "marginTop": "18px" },
  "hw-btn": { "height": "52px", "borderRadius": "26px", "backgroundColor": "#4f378b", "paddingLeft": "30px", "paddingRight": "30px",
    "justifyContent": "center", "alignItems": "center", "marginRight": "18px" },
  "hw-btn-text": { "color": "#eadcff", "fontSize": "22px", "fontWeight": "700", "lineHeight": "28px" },
  "hw-count": { "color": "#8bd49a", "fontSize": "22px", "fontWeight": "700", "lineHeight": "28px" }
} };

// 手写 render 函数（Vue 2 风格：_c(标签, {staticClass, attrs, on}, [子节点])）
var render = function () {
  var _vm = this; var _h = _vm.$createElement; var _c = _vm._self._c || _h;
  return _c('div', { staticClass: ["hw-root"] }, [
    _c('div', { staticClass: ["hw-bar"] }),
    _c('div', { staticClass: ["hw-col"] }, [
      _c('text', { staticClass: ["hw-title"] }, [_vm._v("Hello YdStore")]),
      _c('text', { staticClass: ["hw-sub"] }, [_vm._v("开发者模板 · 936×280 横屏页面 · 点击右侧按钮体验交互")]),
      _c('div', { staticClass: ["hw-row"] }, [
        _c('div', { staticClass: ["hw-btn"], on: { click: function ($event) { return _vm.tapMe(); } } }, [
          _c('text', { staticClass: ["hw-btn-text"] }, [_vm._v("点我 +1")])
        ]),
        _c('text', { staticClass: ["hw-count"] }, [_vm._v(_vm._s(_vm.countText))])
      ])
    ])
  ]);
};

var staticRenderFns = [];
render._withStripped = true;
const __file = 'src/pages/index/index.vue';
const _scopeId = 'data-v-hello-yd';
const _exports = script;
_exports.render = render;
_exports.staticRenderFns = staticRenderFns;
_exports._compiled = true;
_exports._scopeId = _scopeId;
_exports.themes = {};
_exports.style = Object.assign({}, style_0['_']);
_exports.__file = __file;
export { _exports as default };
