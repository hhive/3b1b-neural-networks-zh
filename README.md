# 3Blue1Brown 神经网络专题 · 离线双语学习版

在线访问：https://hhive.github.io/3b1b-neural-networks-zh/

本项目将 [3Blue1Brown 神经网络专题](https://www.3blue1brown.com/?topic=neural-networks) 的 11 个课程页面整理为可离线打开的本地中文 / English / 双语对照网站，保留原课小节、插图、图注、数学公式、课内 MP4 与作者署名，并移植了课内选择题和自由回答思考题的本地交互。

> 非官方学习用译版。正文由机器辅助翻译并经术语与措辞校订，图片内的英文标注保留原样；图文与媒体归其原权利人。原站完整视频、字幕及其他需要联网的专有交互未包含在本离线版中。

## 目录

- `site/`：可直接部署的静态站点（入口为 `site/index.html`），包含双语页面、离线样式、交互脚本、MathJax 与媒体资源。
- `translation-build/`：原始英文页面、中文译文、术语/措辞校订、测验题库、构建与验证脚本。
- `source/`：翻译前采集的原站页面与交互资源记录。
- `tools/`：原站页面与交互组件分析所用的辅助脚本。

## 本地使用

直接打开 `site/index.html` 即可，无需安装依赖或启动服务器；移动文件时请保持 `site/` 内全部 HTML 与 `assets/` 在一起。页面右上角可切换“中文 / English / 双语对照”，默认中文，语言选择、选择题作答状态和自由回答草稿保存在当前浏览器本地存储中。

## 构建与验证

在 `translation-build/` 目录下依次运行：

```powershell
python -X utf8 build.py
python -X utf8 polish.py --check
python -X utf8 localize.py --audit
python -X utf8 verify.py
```

依赖 Python 3、`lxml`，以及 `verify.py` 使用的无头浏览器进行渲染校验。

## 部署

`main` 分支保存完整项目源码；`gh-pages` 分支保存 `site/` 的静态站点内容，由 GitHub Pages 发布。
