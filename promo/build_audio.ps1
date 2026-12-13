param(
    [Parameter(Mandatory = $true)]
    [string]$TextFile,
    [Parameter(Mandatory = $true)]
    [string]$Output,
    [int]$Rate = 1
)

$ErrorActionPreference = "Stop"
Add-Type -AssemblyName System.Speech

$text = Get-Content -LiteralPath $TextFile -Raw -Encoding UTF8
$synth = New-Object System.Speech.Synthesis.SpeechSynthesizer
try {
    $voice = $synth.Voice
    if ($voice.Culture.Name -ne "zh-CN") {
        throw "Set the default SAPI voice to Mandarin (zh-CN) or use build_audio.py --no-synthesize."
    }
    $synth.Rate = $Rate
    $synth.Volume = 92
    $synth.SetOutputToWaveFile($Output)
    $synth.Speak($text)
}
finally {
    $synth.Dispose()
}

Write-Output ("voice={0}; output={1}; bytes={2}" -f $voice.Name, $Output, (Get-Item -LiteralPath $Output).Length)
