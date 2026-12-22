# browser_check.py から呼ばれる、Chrome DevTools Protocol のクライアント（Windows の PowerShell 用）。
# WSL2 から Windows 側の Chrome の loopback ポートに届かないため、Windows 側で動かす。
# 入力: ジョブの JSON（-Jobs）。出力: スクリーンショットと results.json（-Out）。
# ジョブに sections を指定すると、全体の画像の代わりに、h2 の節ごと（冒頭を含む）に切り出した画像を出す。
param(
  [Parameter(Mandatory=$true)][int]$Port,
  [Parameter(Mandatory=$true)][string]$Jobs,
  [Parameter(Mandatory=$true)][string]$Out
)
$ErrorActionPreference = 'Stop'
$jobList = Get-Content -Raw -Encoding UTF8 $Jobs | ConvertFrom-Json

# ページのターゲットを探す（起動直後は待つ）
$target = $null
for ($i = 0; $i -lt 40 -and -not $target; $i++) {
  try {
    $list = Invoke-RestMethod -UseBasicParsing "http://127.0.0.1:$Port/json/list"
    $target = $list | Where-Object { $_.type -eq 'page' } | Select-Object -First 1
  } catch { Start-Sleep -Milliseconds 500 }
}
if (-not $target) { throw 'DevTools に接続できません' }

$ws = New-Object System.Net.WebSockets.ClientWebSocket
$ws.ConnectAsync([Uri]$target.webSocketDebuggerUrl, [Threading.CancellationToken]::None).Wait()
$script:id = 0
$script:events = New-Object System.Collections.ArrayList

function Read-Msg {
  param([int]$TimeoutMs = 30000)
  $buf = New-Object byte[] 65536
  $ms = New-Object System.IO.MemoryStream
  $cts = New-Object System.Threading.CancellationTokenSource($TimeoutMs)
  do {
    $seg = New-Object System.ArraySegment[byte] -ArgumentList @(,$buf)
    $r = $ws.ReceiveAsync($seg, $cts.Token).GetAwaiter().GetResult()
    $ms.Write($buf, 0, $r.Count)
  } until ($r.EndOfMessage)
  [Text.Encoding]::UTF8.GetString($ms.ToArray()) | ConvertFrom-Json
}

function Send-Cdp {
  param([string]$Method, $Params = @{})
  $script:id++
  $myid = $script:id
  $json = @{ id = $myid; method = $Method; params = $Params } | ConvertTo-Json -Depth 20 -Compress
  $bytes = [Text.Encoding]::UTF8.GetBytes($json)
  $seg = New-Object System.ArraySegment[byte] -ArgumentList @(,$bytes)
  $ws.SendAsync($seg, [System.Net.WebSockets.WebSocketMessageType]::Text, $true, [Threading.CancellationToken]::None).Wait()
  while ($true) {
    $m = Read-Msg
    if ($m.id -eq $myid) {
      if ($m.error) { throw ("CDP エラー $Method : " + $m.error.message) }
      return $m.result
    }
    if ($m.method) { [void]$script:events.Add($m) }
  }
}

function Eval-Js {
  param([string]$Expr)
  $r = Send-Cdp 'Runtime.evaluate' @{ expression = [string]$Expr; returnByValue = $true; awaitPromise = $true }
  if ($r.exceptionDetails) { return @{ error = $r.exceptionDetails.exception.description } }
  return $r.result.value
}

function Wait-Load {
  # readyState が complete になるまで待つ
  for ($i = 0; $i -lt 60; $i++) {
    $s = Eval-Js 'document.readyState'
    if ($s -eq 'complete') { return }
    Start-Sleep -Milliseconds 250
  }
}

[void](Send-Cdp 'Page.enable')
[void](Send-Cdp 'Runtime.enable')
[void](Send-Cdp 'Log.enable')

$results = @()
foreach ($j in $jobList) {
  $script:events.Clear()
  $mobile = [bool]$j.mobile
  [void](Send-Cdp 'Emulation.setDeviceMetricsOverride' @{ width = [int]$j.width; height = [int]$j.height; deviceScaleFactor = 1; mobile = $mobile })
  [void](Send-Cdp 'Page.navigate' @{ url = [string]$j.url })
  Start-Sleep -Milliseconds 500
  Wait-Load
  Start-Sleep -Milliseconds ([int]$j.settle)   # Mermaid などの描画を待つ
  $res = [ordered]@{ name = $j.name; url = $j.url; width = $j.width }
  # 操作（メニューを開く、details を開く、検索語を入れる、など）
  $actionResults = @()
  foreach ($a in @($j.actions)) {
    if ($a) { $actionResults += , (Eval-Js $a); Start-Sleep -Milliseconds 400 }
  }
  $res.actions = $actionResults
  # 計測
  $res.metrics = Eval-Js $j.measure
  $res.page = $j.page
  if ($j.sections) {
    # h2 の節ごとに切り出す。冒頭（記事の先頭から最初の h2 の前まで）も1枚。長い節は sectionMaxHeight ごとに分ける
    # デスクトップ幅では、縦スクロールバーの有無で行の折り返しが変わり、測った位置と撮る位置がずれる。
    # 先に画面の高さをページの高さまで広げ（スクロールバーをなくし）、その状態で位置を測って撮る
    if (-not $mobile) {
      $lm0 = Send-Cdp 'Page.getLayoutMetrics'
      $fullH = [Math]::Min(30000, [int][Math]::Ceiling($lm0.cssContentSize.height) + 400)
      [void](Send-Cdp 'Emulation.setDeviceMetricsOverride' @{ width = [int]$j.width; height = $fullH; deviceScaleFactor = 1; mobile = $false })
      Start-Sleep -Milliseconds 800
    }
    # 最初の撮影でレイアウトが変わる（位置がずれる）ので、先に小さく1枚撮ってから位置を測る
    [void](Send-Cdp 'Page.captureScreenshot' @{ format = 'png'; captureBeyondViewport = $true; clip = @{ x = 0; y = 0; width = 10; height = 10; scale = 1 } })
    Start-Sleep -Milliseconds 500
    $secJs = '(function(){var a=document.querySelector("article.article"); if(!a) return []; var sy=window.scrollY; var ar=a.getBoundingClientRect();' +
      'var x=Math.max(0,Math.floor(ar.left)-8), w=Math.min(window.innerWidth-x,Math.ceil(ar.width)+16);' +
      'var hs=Array.prototype.slice.call(a.querySelectorAll("h2")); var out=[]; var start=Math.floor(ar.top+sy);' +
      'var secs=[{id:"lead",title:"(冒頭)",top:start}]; hs.forEach(function(h){secs.push({id:h.id||"h2",title:h.textContent.trim(),top:Math.floor(h.getBoundingClientRect().top+sy)-12});});' +
      'var end=Math.ceil(ar.bottom+sy); secs.forEach(function(s,i){s.bottom=(i+1<secs.length)?secs[i+1].top:end; s.x=x; s.w=w;}); return secs;})()'
    $secs = @(Eval-Js $secJs)
    $maxH = [int]$j.sectionMaxHeight
    $list = @()
    $n = 0
    foreach ($s in $secs) {
      $total = [int]$s.bottom - [int]$s.top
      if ($total -lt 1) { $n++; continue }
      $parts = [int][Math]::Ceiling($total / $maxH)
      # 最後の1枚が上限の4分の1に満たないときは、前の1枚に含める（細切れを避ける）
      if ($parts -gt 1 -and ($total - ($parts - 1) * $maxH) -lt ($maxH / 4)) { $parts-- }
      $safeId = ([string]$s.id).ToLower() -replace '[^a-z0-9-]', '-'
      for ($k = 1; $k -le $parts; $k++) {
        $py = [int]$s.top + ($k - 1) * $maxH
        $ph = [Math]::Min($maxH, [int]$s.bottom - $py)
        if ($k -eq $parts) { $ph = [int]$s.bottom - $py }
        $shot = Send-Cdp 'Page.captureScreenshot' @{ format = 'png'; captureBeyondViewport = $true; clip = @{ x = [int]$s.x; y = $py; width = [int]$s.w; height = $ph; scale = 1 } }
        $fname = ('{0}_w{1}_s{2:d2}-{3}_{4}.png' -f $j.sectionPrefix, $j.width, $n, $safeId, $k)
        [IO.File]::WriteAllBytes((Join-Path $Out $fname), [Convert]::FromBase64String($shot.data))
        $list += , ([ordered]@{ file = $fname; index = $n; id = [string]$s.id; title = [string]$s.title; part = $k; parts = $parts; height = $ph })
      }
      $n++
    }
    $after = @(Eval-Js $secJs)
    $res.layoutDrift = @($after | ForEach-Object { [int]$_.top }) -join ','
    $res.layoutBefore = @($secs | ForEach-Object { [int]$_.top }) -join ','
    $lm = Send-Cdp 'Page.getLayoutMetrics'
    $res.pageHeight = [int][Math]::Ceiling($lm.cssContentSize.height)
    $res.sections = $list
    $res.consoleErrors = @()
    $results += , $res
    continue
  }
  # 全体のスクリーンショット
  $lm = Send-Cdp 'Page.getLayoutMetrics'
  $h = [int][Math]::Ceiling($lm.cssContentSize.height)
  if ($j.maxHeight -and $h -gt [int]$j.maxHeight) { $h = [int]$j.maxHeight }
  $y = 0
  if ($j.clipSelector) {
    # 指定した要素の位置から撮る（長いページの一部を拡大して見るため）
    $top = Eval-Js ("(function(){var e=document.querySelector(" + (ConvertTo-Json ([string]$j.clipSelector)) + "); return e?Math.floor(e.getBoundingClientRect().top+window.scrollY-20):0;})()")
    if ($top -is [int] -or $top -is [double] -or $top -is [long]) { $y = [int]$top }
    if ($j.clipHeight) { $h = [Math]::Min([int]$j.clipHeight, [int][Math]::Ceiling($lm.cssContentSize.height) - $y) } else { $h = [int][Math]::Ceiling($lm.cssContentSize.height) - $y }
  }
  $shot = Send-Cdp 'Page.captureScreenshot' @{ format = 'png'; captureBeyondViewport = $true; clip = @{ x = 0; y = $y; width = [int]$j.width; height = $h; scale = 1 } }
  $png = Join-Path $Out ($j.name + '.png')
  [IO.File]::WriteAllBytes($png, [Convert]::FromBase64String($shot.data))
  $res.pageHeight = $h
  $errs = @()
  foreach ($e in $script:events) {
    if ($e.method -eq 'Runtime.exceptionThrown') { $errs += $e.params.exceptionDetails.text + ' ' + $e.params.exceptionDetails.exception.description }
    elseif ($e.method -eq 'Runtime.consoleAPICalled' -and $e.params.type -in @('error','warning')) { $errs += ($e.params.type + ': ' + (($e.params.args | ForEach-Object { $_.value }) -join ' ')) }
    elseif ($e.method -eq 'Log.entryAdded' -and $e.params.entry.level -in @('error','warning')) { $errs += ($e.params.entry.level + ': ' + $e.params.entry.text + ' ' + $e.params.entry.url) }
  }
  $res.consoleErrors = $errs
  $results += , $res
}
$results | ConvertTo-Json -Depth 8 | Set-Content -Encoding UTF8 (Join-Path $Out 'results.json')
$ws.Dispose()
