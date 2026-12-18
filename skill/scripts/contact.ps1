# Local-only preflight. Returns counts and flags, never the recognized words.
param([Parameter(Mandatory=$true)][string]$Manifest)
$ErrorActionPreference="Stop"
Add-Type -AssemblyName System.Runtime.WindowsRuntime
$null=[Windows.Storage.StorageFile,Windows.Storage,ContentType=WindowsRuntime]
$null=[Windows.Storage.Streams.IRandomAccessStream,Windows.Storage.Streams,ContentType=WindowsRuntime]
$null=[Windows.Graphics.Imaging.BitmapDecoder,Windows.Graphics.Imaging,ContentType=WindowsRuntime]
$null=[Windows.Graphics.Imaging.SoftwareBitmap,Windows.Graphics.Imaging,ContentType=WindowsRuntime]
$null=[Windows.Media.Ocr.OcrEngine,Windows.Foundation,ContentType=WindowsRuntime]
$null=[Windows.Media.Ocr.OcrResult,Windows.Foundation,ContentType=WindowsRuntime]
$asTaskMethod=[System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object {
    $_.Name -eq 'AsTask' -and $_.IsGenericMethodDefinition -and $_.GetGenericArguments().Length -eq 1 -and $_.GetParameters().Length -eq 1 -and $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1'
} | Select-Object -First 1

$null=[Windows.Graphics.Imaging.BitmapTransform,Windows.Graphics.Imaging,ContentType=WindowsRuntime]
$null=[Windows.Graphics.Imaging.BitmapBounds,Windows.Graphics.Imaging,ContentType=WindowsRuntime]
function Wait-DramaOperation($operation,[Type]$type) {
    $task=$asTaskMethod.MakeGenericMethod($type).Invoke($null,@($operation))
    $task.GetAwaiter().GetResult()
}
$languages=[Windows.Media.Ocr.OcrEngine]::AvailableRecognizerLanguages
$lang=$languages|Where-Object LanguageTag -like 'zh*'|Select-Object -First 1
if (-not $lang) {throw 'Chinese offline OCR unavailable'}
$engine=[Windows.Media.Ocr.OcrEngine]::TryCreateFromLanguage($lang)
$paths=Get-Content -LiteralPath $Manifest -Encoding UTF8 -Raw | ConvertFrom-Json
$results=foreach($item in $paths) {
    $p=(Get-Item -LiteralPath $item -ErrorAction Stop).FullName
    if($p -notmatch '^[A-Za-z]:\\.+\.(jpe?g|png)$') {throw 'Local image expected'}
    $file=Wait-DramaOperation ([Windows.Storage.StorageFile]::GetFileFromPathAsync($p)) ([Windows.Storage.StorageFile])
    $stream=Wait-DramaOperation ($file.OpenAsync([Windows.Storage.FileAccessMode]::Read)) ([Windows.Storage.Streams.IRandomAccessStream])
    try {
        $decoder=Wait-DramaOperation ([Windows.Graphics.Imaging.BitmapDecoder]::CreateAsync($stream)) ([Windows.Graphics.Imaging.BitmapDecoder])
        $bitmap=Wait-DramaOperation ($decoder.GetSoftwareBitmapAsync()) ([Windows.Graphics.Imaging.SoftwareBitmap])
        try {
            $r=Wait-DramaOperation ($engine.RecognizeAsync($bitmap)) ([Windows.Media.Ocr.OcrResult])
            $s=($r.Text.Normalize([Text.NormalizationForm]::FormKC) -replace '[\s().-]','')
            $suspicious=($s -match '电话|订餐|联系|微信|扫码|热线|餐电|[0-9]{4,}')
            $wid=$bitmap.PixelWidth
            $hei=$bitmap.PixelHeight
            # Recognize overlapping bands separately when the full scene swamps small lettering.
            for($b=0; $b -lt 9 -and -not $suspicious; $b++){
                $scale=1.0
                $W=$wid
                $H=[math]::Floor($hei*$scale)
                $bounds=New-Object Windows.Graphics.Imaging.BitmapBounds
                $bounds.X=0
                $bounds.Y=[math]::Floor($H*$b/10)
                $bounds.Width=$W
                $bounds.Height=[math]::Floor($H/5)
                $transform=New-Object Windows.Graphics.Imaging.BitmapTransform
                $transform.ScaledWidth=$W
                $transform.ScaledHeight=$H
                $transform.Bounds=$bounds
                $op=$decoder.GetSoftwareBitmapAsync([Windows.Graphics.Imaging.BitmapPixelFormat]::Bgra8,[Windows.Graphics.Imaging.BitmapAlphaMode]::Ignore,$transform,[Windows.Graphics.Imaging.ExifOrientationMode]::IgnoreExifOrientation,[Windows.Graphics.Imaging.ColorManagementMode]::DoNotColorManage)
                $band=Wait-DramaOperation $op ([Windows.Graphics.Imaging.SoftwareBitmap])
                try{
                    $extra=Wait-DramaOperation ($engine.RecognizeAsync($band)) ([Windows.Media.Ocr.OcrResult])
                    $compact=$extra.Text.Normalize([Text.NormalizationForm]::FormKC) -replace '[\s().-]',''

                    $suspicious=($compact -match '电话|订餐|联系|微信|扫码|热线|餐电|[0-9].{0,2}[0-9].{0,2}[0-9]')
                }finally{$band.Dispose()}
            }
            $hash=[Security.Cryptography.SHA256]::Create()
            try { $digest=[BitConverter]::ToString($hash.ComputeHash([IO.File]::ReadAllBytes($p))).Replace('-','').ToLowerInvariant() }
            finally { $hash.Dispose() }
            [PSCustomObject]@{sha256=$digest
              width=$bitmap.PixelWidth;height=$bitmap.PixelHeight;lines=$r.Lines.Count
              possible_contact=$suspicious;status=if($suspicious){"hold"}else{"unverified"};requires_visual_check=$true}
        } finally {$bitmap.Dispose()}
    } finally {$stream.Dispose()}
}
ConvertTo-Json -InputObject @($results) -Depth 4 -Compress
