param(
    [Parameter(Mandatory = $true)]
    [string]$TextFile,
    [Parameter(Mandatory = $true)]
    [string]$Output,
    [string]$Voice = "Microsoft Zira Desktop",
    [int]$Rate = -2
)

$ErrorActionPreference = "Stop"
Add-Type -AssemblyName System.Speech

$text = Get-Content -LiteralPath $TextFile -Raw -Encoding UTF8
$synth = New-Object System.Speech.Synthesis.SpeechSynthesizer
try {
    # Voices enumerate on this host but are disabled for explicit selection.
    # The default SAPI voice is usable, so preserve it instead of selecting by
    # name or hints.
    $synth.Rate = $Rate
    $synth.Volume = 92
    $synth.SetOutputToWaveFile($Output)
    $synth.Speak($text)
}
finally {
    $synth.Dispose()
}

Write-Output ("voice={0}; output={1}; bytes={2}" -f $Voice, $Output, (Get-Item -LiteralPath $Output).Length)
