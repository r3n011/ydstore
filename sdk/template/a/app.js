function _collectFalconEventIds(name, callback)
{
  const evtList = $falcon.eventMap[name];
  if (evtList) {
    if (callback) {
      const index = evtList.findIndex(item => item.callback === callback || item.id === callback);
      if (index !== -1) {
        return [evtList[index].id]
      }
    } else {
      return evtList.map((item) => item.id)
    }
  }
  return []
}

class PageRes extends $falcon.Page {
  constructor() {
    super();
    this.falconOnTokens = [];
    this.timeoutTokens = new Set();
    this.intervalTokens = new Set();
  }
  on(name, callback) {
    const token = $falcon.on(name, callback);
    this.falconOnTokens.push([token, name]);
    return token
  }
  off(name, callback) {
    const falconOnTokens2 = [];
    let idsWillRemoved = _collectFalconEventIds(name, callback);
    idsWillRemoved = new Set(idsWillRemoved);
    for (let [token, name] of this.falconOnTokens) {
      if (idsWillRemoved.has(token)) {
        continue
      }
      falconOnTokens2.push([token, name]);
    }
    this.falconOnTokens = falconOnTokens2;
    $falcon.off(name, callback);
  }
  trigger(name, options) {
    $falcon.trigger(name, options);
  }
  setTimeout(func, ms) {
    const token = setTimeout(() => {
      this.timeoutTokens.delete(token);
      func();
    }, ms);
    this.timeoutTokens.add(token);
    return token
  }
  setInterval(func, ms) {
    const token = setInterval(func, ms);
    this.intervalTokens.add(token);
    return token
  }
  clearTimeout(token) {
    this.timeoutTokens.delete(token);
    clearTimeout(token);
  }
  clearInterval(token) {
    this.intervalTokens.delete(token);
    clearInterval(token);
  }
  release() {
    for (let [token, name] of this.falconOnTokens) {
      $falcon.off(name, token);
    }
    this.falconOnTokens.length = 0;
    for (let token of this.timeoutTokens) {
      clearTimeout(token);
    }
    this.timeoutTokens.clear();
    for (let token of this.intervalTokens) {
      clearInterval(token);
    }
    this.intervalTokens.clear();
  }
}

class BasePage extends PageRes {
  constructor() {
    super();
  }
  async sleep(ms) {
    return new Promise((resolve) => {
      this.setTimeout(() => {
        resolve();
      }, ms);
    })
  }
  onLoad(options) {
    super.onLoad(options);
    this.options = options;
  }
  onNewOptions(options) {
    super.onNewOptions(options);
    this.options = options;
  }
  onShow() {
    super.onShow();
    if (this.$root && this.$root.onShow) {
      this.$root.onShow();
    }
  }
  onHide() {
    super.onHide();
    if (this.$root && this.$root.onHide) {
      this.$root.onHide();
    }
  }
  onUnload() {
    try {
      super.onUnload();
      if (this.$root && this.$root.onUnload) {
        this.$root.onUnload();
      }
    } finally {
      if (this.release) {
        this.release();
      }
    }
  }
  beforeVueInstantiate(Vue) {
    try {
      Vue.prototype.$workspace = globalThis.$workspace;
      Vue.prototype.$appid = globalThis.$appid;
    } catch (err) {
      console.log(err);
    }
  }
}

class App extends $falcon.App {
  constructor() {
    super();
  }
  onLaunch(options) {
    super.onLaunch(options);
    $falcon.useDefaultBasePageClass(BasePage);
  }
  onShow() {
    super.onShow();
  }
  onHide() {
    super.onHide();
  }
  onDestroy() {
    super.onDestroy();
  }
}

try {
  globalThis['window'] = {
    requestAnimationFrame,
    cancelAnimationFrame
  };
} catch (err) {
  console.log(err);
}

try {
  globalThis['process'] = {
    env: {
      NODE_ENV: 'production'
    }
  };
} catch (err) {
  console.log(err);
}

var App$1 = App;

App$1.meta = {
  "pages": {
    "index": "pages/index/index.vue"
  },
  "options": {
    "style": {
      "lessPaths": [
        "styles"
      ]
    }
  },
  "meta": {
    "otaVersion": "4.61.0"
  },
  "props": {
    "supportUninstall": true,
    "addDesktop": {
      "coco_platform": true,
      "almond_platform": true,
      "x3s_platform": true,
      "plum_platform": true,
      "pear_platform": true,
      "peach_platform": true,
      "exam_platform": true,
      "hermes_platform": true,
      "melon_platform": true,
      "olive_platform": true,
      "apollo_platform": true,
      "hermes_plus_platform": true,
      "y03_platform": true,
      "y06_platform": true,
      "y05_platform": true,
      "y02_1_platform": true,
      "y07_platform": true,
      "y16_platform": true
    }
  }
};
App$1.meta.name = 'hello-ydstore';
App$1.meta.version = '1.0.0';
App$1.meta.isSingleJsBundle = false;
$falcon.__AppClazz = App$1;
$falcon.__loadModuleDefault = async function (fileName) {
  if(App$1.__pages && App$1.__pages[fileName]){
    return App$1.__pages[fileName];
  } else {
    try{
      const pagePath = './' + fileName + '.js';
      let mod = await import(pagePath);
      return mod.default;
    } catch(e){
      console.log('loadModuleDefault error', fileName, e.message, e.stack);
    }
  }
};
$falcon.__KEYFRAMES = [];
