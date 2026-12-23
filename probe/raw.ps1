param([Parameter(ValueFromRemainingArguments)][string[]]$Files)
$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [Text.Encoding]::UTF8
Add-Type -AssemblyName System.Runtime.WindowsRuntime
$null = [Windows.Media.Ocr.OcrEngine, Windows.Foundation, ContentType = WindowsRuntime]
$null = [Windows.Graphics.Imaging.BitmapDecoder, Windows.Foundation, ContentType = WindowsRuntime]
$null = [Windows.Media.FaceAnalysis.FaceDetector, Windows.Foundation, ContentType = WindowsRuntime]
$asTask = [System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object {
  $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1' } | Select-Object -First 1
function Await($operation, $type) { $asTask.MakeGenericMethod($type).Invoke($null, @($operation)).GetAwaiter().GetResult() }
foreach ($tag in [Windows.Media.Ocr.OcrEngine]::AvailableRecognizerLanguages | ForEach-Object LanguageTag) {
  $engine = [Windows.Media.Ocr.OcrEngine]::TryCreateFromLanguage([Windows.Globalization.Language]::new($tag))
  foreach ($f in $Files) {
    $stream = [IO.WindowsRuntimeStreamExtensions]::AsRandomAccessStream([IO.File]::OpenRead((Resolve-Path -LiteralPath $f).Path))
    $decoder = Await ([Windows.Graphics.Imaging.BitmapDecoder]::CreateAsync($stream)) ([Windows.Graphics.Imaging.BitmapDecoder])
    $bitmap = Await ($decoder.GetSoftwareBitmapAsync('Bgra8', 'Premultiplied')) ([Windows.Graphics.Imaging.SoftwareBitmap])
    $clock = [Diagnostics.Stopwatch]::StartNew()
    $result = Await ($engine.RecognizeAsync($bitmap)) ([Windows.Media.Ocr.OcrResult])
    "== $tag $f $($bitmap.PixelWidth)x$($bitmap.PixelHeight) angle=$($result.TextAngle) $($clock.ElapsedMilliseconds) ms"
    foreach ($line in $result.Lines) {
      "  LINE [$($line.Text)]"
      foreach ($w in $line.Words) { $b = $w.BoundingRect; "    [$($w.Text)] x=$($b.X) y=$($b.Y) w=$($b.Width) h=$($b.Height)" }
    }
  }
}
