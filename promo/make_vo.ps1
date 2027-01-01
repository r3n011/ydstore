# 生成 YdStore 宣传片中文旁白（Windows SAPI 语音，离线）
# 运行：powershell -ExecutionPolicy Bypass -File ydstore\promo\make_vo.ps1
$ErrorActionPreference = "Stop"
Add-Type -AssemblyName System.Speech
$here = Split-Path -Parent $MyInvocation.MyCommand.Path
$voDir = Join-Path $here "vo"
New-Item -ItemType Directory -Force -Path $voDir | Out-Null

$voice = "Microsoft Kangkang"
$rate = 0        # -10..10
$lines = [ordered]@{
    "01_hero"    = "YdStore，为有道词典笔 Y18 而生的应用商店。"
    "02_pain"    = "词典笔很好用，可桌面上的应用，总是那么几个。"
    "03_solution"= "现在，把商店装进手机。YdStore 从你的壁纸取色，Material You 风格，顺滑、克制、好看。"
    "04_connect" = "一根 C to C 数据线连上词典笔，自动完成握手与解锁。无需 root，也不碰其它设备。"
    "05_install" = "在手机上点一下安装：下载、校验、推送，几秒钟，应用就出现在词典笔桌面上。"
    "06_showcase"= "工具箱、计算器、音乐播放器、炫酷主页，还有更多，等你来上架。"
    "07_dev"     = "开发者，用 AI 就够了。接入 YdStore M C P，从建工程、写页面、校验到打包，一条链路完成。"
    "08_outro"   = "YdStore。官方源与开发者文档都在 GitHub。现在，来上架你的第一个应用。"
}

foreach ($k in $lines.Keys) {
    $s = New-Object System.Speech.Synthesis.SpeechSynthesizer
    $s.SelectVoice($voice)
    $s.Rate = $rate
    $s.Volume = 100
    $out = Join-Path $voDir ($k + ".wav")
    $s.SetOutputToWaveFile($out)
    $s.Speak($lines[$k])
    $s.Dispose()
    Write-Host ("VO {0} -> {1} ({2} bytes)" -f $k, $out, (Get-Item $out).Length)
}
