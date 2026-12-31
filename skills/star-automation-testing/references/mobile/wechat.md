# 微信小程序

按 app.json 页面和分包、WXML 选择器、事件与业务规则设计，检查授权拒绝、页面栈、重新进入和状态同步。开发者工具模拟器不能证明真机兼容性、真实支付或微信系统授权行为。

执行使用 wechat。仅对可信测试工程，在用例文件所在工程安装 miniprogram-automator（验证协议版本 0.13.0，含旧依赖，隔离使用）。微信开发者工具中打开目标项目并启用本机自动化端口，核实项目 AppID、测试环境与端口。连接已有窗口，校验 start 路径，结束只断开。CSS 选择器用当前页 $，exists 只表示节点存在。page 断言页面路径。不会切换项目或启动真实微信。

```json
{"platform":"wechat","port":9420,"start":"pages/home/index","cases":[{"id":"W01","tags":["smoke"],"steps":[{"op":"tap","selector":"#profile"},{"op":"page","value":"pages/profile/index"}]}]}
```
