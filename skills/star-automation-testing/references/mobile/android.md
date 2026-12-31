# Android 原生 App

从 Manifest、界面资源、测试构建和业务规则确定包名、入口和资源 ID。设计时考虑返回栈、旋转、权限拒绝、恢复、重复操作和离线重试。跨应用系统弹窗、扫码、WebView 切换不在当前执行器范围。不要把设计候选计为实测。

执行使用 android。要求已安装测试包的专用设备、ADB、已启动的本机 Appium + UiAutomator2，默认端口 4723，覆盖用 STAR_APPIUM_PORT。用 adb devices 核对 serial。不会安装 APK 或重置应用；每步检查当前包。selector 使用 id:完整资源ID 或 accessibility id:描述。

```json
{"platform":"android","serial":"emulator-5554","package":"com.example.demo","activity":".MainActivity","cases":[{"id":"A01","tags":["smoke"],"steps":[{"op":"tap","selector":"accessibility id:我的"},{"op":"text","selector":"id:com.example.demo:id/title","value":"个人中心"}]}]}
```
