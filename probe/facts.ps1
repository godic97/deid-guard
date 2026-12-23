"PS $($PSVersionTable.PSVersion) CLR $($PSVersionTable.CLRVersion) lang $($ExecutionContext.SessionState.LanguageMode) apartment $([Threading.Thread]::CurrentThread.ApartmentState)"
(Get-CimInstance Win32_OperatingSystem | Select-Object Caption, Version, ProductType | Out-String).Trim()
"NET release $((Get-ItemProperty 'HKLM:\SOFTWARE\Microsoft\NET Framework Setup\NDP\v4\Full').Release) LongPathsEnabled $((Get-ItemProperty 'HKLM:\SYSTEM\CurrentControlSet\Control\FileSystem').LongPathsEnabled)"
"culture $((Get-Culture).Name) OEM $([Console]::OutputEncoding.CodePage) ANSI $([Text.Encoding]::Default.CodePage)"
$types = 'Windows.Media.Ocr.OcrEngine, Windows.Foundation, ContentType=WindowsRuntime',
  'Windows.Data.Pdf.PdfDocument, Windows.Foundation, ContentType=WindowsRuntime',
  'Windows.Media.FaceAnalysis.FaceDetector, Windows.Foundation, ContentType=WindowsRuntime',
  'Windows.Graphics.Imaging.BitmapDecoder, Windows.Foundation, ContentType=WindowsRuntime',
  'Windows.Globalization.Language, Windows.Foundation, ContentType=WindowsRuntime'
foreach ($t in $types) { $r = [Type]::GetType($t); "$t -> $r" }
try { "OCR languages: $(([Windows.Media.Ocr.OcrEngine]::AvailableRecognizerLanguages | ForEach-Object LanguageTag) -join ', ')" } catch { "OCR languages failed: $_" }
try { "MaxImageDimension $([Windows.Media.Ocr.OcrEngine]::MaxImageDimension)" } catch { "Max failed: $_" }
try { "FaceDetector.IsSupported $([Windows.Media.FaceAnalysis.FaceDetector]::IsSupported)" } catch { "Face failed: $_" }
try { "Face formats $(([Windows.Media.FaceAnalysis.FaceDetector]::GetSupportedBitmapPixelFormats()) -join ', ')" } catch { "Face formats failed: $_" }
try { "WIC decoders: $(([Windows.Graphics.Imaging.BitmapDecoder]::GetDecoderInformationEnumerator() | ForEach-Object { $_.FriendlyName }) -join '; ')" } catch { "decoders failed: $_" }
"Korean fonts: $((Get-ChildItem C:\Windows\Fonts -Include 'malgun*','gulim*','batang*' -Recurse | ForEach-Object Name) -join ', ')"
"pdftotext on PATH: $((Get-Command pdftotext.exe -ErrorAction SilentlyContinue -All | ForEach-Object Source) -join '; ')"
"git: $((Get-Command git.exe -ErrorAction SilentlyContinue -All | ForEach-Object Source) -join '; ')"
"Git for Windows pdftotext: $((Get-ChildItem 'C:\Program Files\Git' -Recurse -Filter 'pdftotext*' -ErrorAction SilentlyContinue | ForEach-Object FullName) -join '; ')"
"Media features: $((Get-WindowsFeature *Media* -ErrorAction SilentlyContinue | ForEach-Object { "$($_.Name)=$($_.InstallState)" }) -join '; ')"
"startup seconds: $((Measure-Command { powershell.exe -NoProfile -NonInteractive -Command 'exit' }).TotalSeconds)"
